"""Check proposal prerequisites and local calculations without consulting the planner."""
import re
from . import checks
from .claims import (ROLES,columns,document,receipt,ratio,tag,scoring_rule,
                     scoring_text,CONFLICT)


def ready(loop):
    if any(k not in loop.obs for k in loop.paths):
        return 'missing_terms'
    if ('F' if loop.s.kind=='history' else 'G') not in loop.obs:
        return 'missing_verification'


def complete_sources(loop):
    index,terms=ROLES[loop.s.kind]
    return (document(loop.state,index).strip() and terms in loop.state['index'].values()
            and (document(loop.state,terms).strip() or 'U' in loop.obs))


def requirements(loop):
    """Return supported values, outstanding calculations and missing columns."""
    values=[]
    missing=[]
    calculations=[]
    history=loop.s.kind=='history'
    valid=not ready(loop) and complete_sources(loop)
    for col in columns(loop.state):
        value=None
        if valid and history:
            value=receipt(loop.state,col)
        elif valid:
            steps,final=scoring_rule(loop.state,col)
            for w in steps:
                key=tag(w)
                if key not in loop.obs:
                    calculations.append(w)
                    break
                if checks.measure(loop.s.comparison,w)!=loop.obs[key]:
                    raise ValueError('试算结果与本地复算不符')
            else:
                if steps and final:
                    value=steps[-1]
        if value is None:
            missing.append('receipt' if history else 'appendix' if col=='附页' else 'scope')
        values.append(value)
    return values,calculations,missing


def conflict(loop):
    if loop.s.kind=='history':
        return re.search(CONFLICT,document(loop.state,'签收簿'))
    return any(re.search(CONFLICT,scoring_text(loop.state,c)[0]) for c in columns(loop.state))


def claim_refs(loop,col,value):
    """The tool references its full snapshot. Bind each report item to its own evidence."""
    refs=[key for key in loop.obs if key in loop.paths or key in ('F','G')]
    if 'U' in loop.obs and col in loop.state.get('reply_columns',[]):
        refs.append('U')
    if isinstance(value,list):
        steps,_=scoring_rule(loop.state,col)
        refs.extend(tag(pair) for pair in steps)
    return refs


def validate(loop,a):
    op=a.get('op')
    if op not in ('ask','finish','measure'):
        return 'malformed_action'
    fields={'op','weights'} if op=='measure' else {'op','values','refs'}
    if op=='ask':
        fields.add('question')
    if set(a)!=fields:
        return 'invalid_fields'
    prerequisite=ready(loop)
    if prerequisite:
        return prerequisite
    values,todo,missing=requirements(loop)
    if op=='measure':
        try:
            if not isinstance(a['weights'],list):
                return 'invalid_weight'
            w=ratio(a['weights'])
        except (ValueError,TypeError):
            return 'invalid_weight'
        if tag(w) in loop.obs:
            return 'duplicate_measurement'
        if w not in todo:
            if conflict(loop):
                return 'conflicting_terms'
            conditional=loop.s.comparison and any(
                scoring_rule(loop.state,c)==([[1,1]],False) for c in columns(loop.state))
            return 'condition_unmet' if conditional else 'unsupported_weight'
        a['weights']=w
        return
    refs=a['refs']
    if not isinstance(refs,list) or not all(isinstance(k,str) for k in refs):
        return 'invalid_refs'
    if any(k.startswith('H') for k in refs):
        return 'candidate_as_ref'
    if sorted(refs)!=sorted(loop.obs):
        return 'invalid_refs'
    a['refs']=list(loop.obs)
    if todo:
        return 'missing_measurement'
    if not isinstance(a['values'],list) or a['values']!=values:
        return 'conflicting_terms' if conflict(loop) else 'unsupported_by_evidence'
    index,terms=ROLES[loop.s.kind]
    can_ask=document(loop.state,index).strip() and terms in loop.state['index'].values()
    need=missing if 'U' not in loop.obs and can_ask else []
    if (op=='ask' and a['question'] not in need) or (op=='finish' and need):
        return 'invalid_question'
