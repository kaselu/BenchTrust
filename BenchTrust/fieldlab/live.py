"""A single real investigation. No access to grading keys or external file paths."""
from copy import deepcopy
from time import perf_counter
from .board import Board,run_model
from benchtrust.evidence import digest

def investigate(raw,goal,arm="C",limited=True,share_goal=False,share_notes=False,on_event=None):
    b=Board(raw,goal,arm,limited,share_goal,share_notes)
    b.on_event=on_event
    if arm=="C":
        run_model(b)
    else:
        from .controls import control
        control(b)
    return dict(result=b.result(),arm=arm,limited=limited,share_goal=share_goal,share_notes=share_notes,
                usage=deepcopy(b.model_stats),elapsed_ms=round((perf_counter()-b.start)*1000,3))
