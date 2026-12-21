"""Studio SP2: scoped synthetic quotas only, never a monetary ledger."""
import json

from contextlib import contextmanager

from backend.planning.span_plan import Planner, decode, isolated
from backend.planning.validation import canonical_plan_sha256
from backend.synthesis.grounded import digest
from backend.synthesis.insight import MockJournal
from .reader import Stop


def provision(conn):
    # Only called during creation of a dedicated local table profile.
    conn.execute("""
        CREATE SCHEMA table_scope;
        CREATE TABLE table_scope.insight_mock_calls (
            call_key text PRIMARY KEY CHECK (length(call_key)=64),
            fingerprint text NOT NULL CHECK (length(fingerprint)=64),
            state text NOT NULL CHECK (state IN ('unknown','rejected','ready')),
            reserved integer NOT NULL CHECK (reserved=24576),
            response jsonb, checksum text,
            CHECK ((state='ready' AND response IS NOT NULL AND checksum IS NOT NULL)
                OR (state<>'ready' AND response IS NULL AND checksum IS NULL))
        )
    """)


class ScopeJournal(MockJournal):
    # One bounded request and response per distinct attempt, in synthetic
    # byte units. No release after timeout, rejection, restart or replay.

    reserve_units = 16384+8192
    cap = 1024*reserve_units

    def __init__(self,connections):
        @contextmanager
        def scoped():
            # Keep the frozen completion CAS on its original relation name,
            # with a dedicated schema and no lookup in the public ledger.
            with connections() as conn,conn.transaction():
                conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                conn.execute("SET LOCAL search_path TO pg_catalog, table_scope, pg_temp")
                yield conn
        super().__init__(scoped)

    def reserve(self,key,fingerprint):
        # Only reservation writers touch totals. The runtime has no
        # table-wide UPDATE privilege. Serialize those writers per DB and
        # read the committed sum in the following statement.
        with self.connections() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(1936748082,2)")
            row = conn.execute(
                "SELECT fingerprint,state,response,checksum FROM table_scope.insight_mock_calls "
                "WHERE call_key=%s",(key,)).fetchone()
            if row:
                if row[0]!=fingerprint or row[1]!="ready":
                    if row[0]==fingerprint and row[1]=="rejected":
                        raise Stop("clarify")
                    raise Stop("planner_review")
                if row[3]!=digest([key,fingerprint,row[2]]):
                    raise Stop("planner_review")
                return row[2]
            used, = conn.execute("SELECT coalesce(sum(reserved),0) FROM table_scope.insight_mock_calls").fetchone()
            if used+self.reserve_units>self.cap:
                raise Stop("planner_quota")
            conn.execute("INSERT INTO table_scope.insight_mock_calls(call_key,fingerprint,state,reserved) "
                         "VALUES(%s,%s,'unknown',%s)",(key,fingerprint,self.reserve_units))

    def exchange(self,request,payload,transport,recheck,validate):
        key = canonical_plan_sha256(request)
        fingerprint = digest(["offline-only-v2","scope-spans-v2",key,
                              self.reserve_units,self.cap])
        recheck()
        try:
            prior = self.reserve(key,fingerprint)
        except Stop:
            raise
        except Exception:
            raise Stop("planner_review") from None
        recheck()
        if prior is not None:
            try:
                plan = decode(json.dumps(prior,separators=(",",":")))
            except (TypeError,ValueError):
                raise Stop("planner_review") from None
            validate(plan)
            return plan

        # The unknown state has committed. A lost process, an authorization
        # change, or lost acknowledgement cannot cause an automatic resend.
        try:
            raw = transport(payload)
        except ValueError:
            raw = ""
        except Exception:
            raise Stop("planner_review") from None
        recheck()
        try:
            plan = decode(raw)
            validate(plan)
        except (Stop,ValueError,RecursionError):
            self.commit_result(key,fingerprint,None)
            raise Stop("clarify") from None
        recheck()
        self.commit_result(key,fingerprint,plan.model_dump(mode="json"))
        return plan

    def commit_result(self,key,fingerprint,result):
        try:
            self.finish(key,fingerprint,result)
        except Exception:
            raise Stop("planner_review") from None


def offline_planner(profile):
    # Deliberately no provider lookup, URL, environment switch or live mode.
    return Planner(isolated,ScopeJournal(profile.connections))
