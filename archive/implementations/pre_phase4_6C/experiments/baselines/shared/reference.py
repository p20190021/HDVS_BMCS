"""Load the accepted independent Fraction oracle without production validator reuse."""
import importlib.util
from .runtime import ROOT
spec=importlib.util.spec_from_file_location('comparison_independent_reference',ROOT/'RQ1 experiments/scripts/reference.py')
reference=importlib.util.module_from_spec(spec);spec.loader.exec_module(reference)
oracle=reference.oracle

def assert_outputs(output,originals,sigma=1,smt=5000,mtv=6666):
    expected=oracle(originals,sigma,smt,mtv)
    assert output['acceptance']==expected['acceptance'] and output['scores']==expected['scores']
    return {'publisher_rows':len(originals)*len(originals[0]),'acceptance_disagreements':0,'max_encoded_score_error':0,'expected':expected}
