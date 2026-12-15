"""Exact descriptive two-period shift-share identity over complete aligned groups."""
from fractions import Fraction


def decomposition(numerators,denominators):
    labels=sorted(numerators)
    old=sum(denominators[k][-2] for k in labels)
    new=sum(denominators[k][-1] for k in labels)
    pooled=tuple(sum(numerators[k][i] for k in labels)/sum(denominators[k][i] for k in labels)
                 for i in range(len(numerators[labels[0]])))
    rows=[]
    standardized=Fraction(0)
    for k in labels:
        a,b=numerators[k][-2:]
        x,y=denominators[k][-2:]
        standardized+=(x/old)*(b/y)
        rows.append(dict(segment=k,before=str(a/x),after=str(b/y),delta=str(b/y-a/x),
                         old_share=str(x/old),new_share=str(y/new)))
    prior,current=pooled[-2:]
    reversal=all((current-prior)*Fraction(r["delta"])<0 for r in rows)
    return pooled,dict(groups=rows,standardized=str(standardized),within=str(standardized-prior),
                       composition=str(current-standardized),reversal=reversal)
