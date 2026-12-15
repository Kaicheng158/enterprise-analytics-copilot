"""Authorized aggregate adapter. Segment labels are server-side pseudonyms."""
from fractions import Fraction
from backend.datasets.analysis_models import DatasetAggregateInput
from backend.tools.registry import ToolRegistryError
from .core import Stop,need,digest


class AuthorizedSeries:
    def __init__(self,runtime,binding,period,segment=None):
        self.runtime,self.binding=runtime,binding
        self.period,self.segment=period,segment
        self.context=self._context()

    def _context(self):
        try:
            return self.runtime.binding_context(self.binding)
        except ToolRegistryError:
            raise Stop("abort","not_authorized") from None

    def identity(self):
        current=self._context()
        need(current==self.context,"authorization_changed")
        return digest(current.model_dump(mode="json"))

    def read(self,name,split,catalog):
        self.identity()
        dims=[self.period]
        if split:
            need(bool(self.segment),"dimension_scope")
            dims.append(self.segment)
        specs=[dict(result_id="amount",function="sum",field=name),
               dict(result_id="valid",function="count_non_null",field=name),
               dict(result_id="total",function="count_rows")]
        req=DatasetAggregateInput(binding=self.binding,group_by=dims,aggregations=specs,limit=200)
        try:
            out=self.runtime.aggregate(req)
        except ToolRegistryError:
            raise Stop("abort","aggregate_failed") from None
        self.identity()
        need(out.operation=="aggregate" and out.project_id==self.context.project_id
             and out.parameters_sha256==digest(req.model_dump(mode="json"))
             and all(getattr(out,k)==v for k,v in self.binding.model_dump().items()),"scope")
        need(out.status=="completed" and not out.findings and out.rows,"incomplete","clarify")
        need(out.sources and all(s.normalized_sha256==self.context.normalized_sha256
             and s.table_index==1 and s.project_id==out.project_id and
             all(getattr(s,k)==v for k,v in self.binding.model_dump().items())
             for s in out.sources),"source")
        need(sum(int(next(c.result.value for c in row.measures if c.key=="total"))
                 for row in out.rows)==out.matched_rows==out.scanned_rows,"row_coverage")
        groups={}
        for row in out.rows:
            need([d.key for d in row.dimensions]==dims,"dimensions")
            period=row.dimensions[0].result.value
            segment=""
            if split:
                label=row.dimensions[1].result.value
                need(bool(label),"missing_group","clarify")
                segment="g_"+digest([self.context.normalized_sha256,label])[:12]
            cells={c.key:c.result for c in row.measures}
            need(set(cells)=={"amount","total","valid"},"measure")
            need(cells["total"].value==cells["valid"].value and cells["amount"].value is not None,
                 "missing_data","clarify")
            need(cells["amount"].unit==dict(catalog.units)[name],"unit")
            mapping=groups.setdefault(segment,{})
            need(period not in mapping,"duplicate_period")
            mapping[period]=Fraction(cells["amount"].value)
        matrix={}
        for label,periods in groups.items():
            need(set(periods)==set(catalog.periods),"missing_period","clarify")
            matrix[label]=tuple(periods[k] for k in catalog.periods)
        return matrix,digest(out.model_dump(mode="json"))
