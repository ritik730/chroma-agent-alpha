import numpy as np
from chroma_phase3.benchmark import eval_predictions, pred_match, cand_match, taxonomy

def test_key14_match_counts_top1():
    truth = {"compound_name": "biphenyl", "inchikey": "ZUOUZKKEUPVFJK-UHFFFAOYSA-N",
             "acceptable_isomer_tie_inchikeys": ["KXYAVSFOJVUIHT-UHFFFAOYSA-N"]}
    pred = {"compound_name": "BIPHENYL", "inchikey": "ZUOUZKKEUPVFJK-UHFFFAOYSA-N", "msi_level": 2, "top3": []}
    assert pred_match(pred, truth)
    m = eval_predictions([pred], [truth], [1.0])
    assert m["top1_acc"] == 1.0 and m["false_id_over_total"] == 0.0

def test_wrong_call_false_id_and_absent_never_matches():
    truth = {"compound_name": "methyl tridecanoate (C13:0 FAME)", "inchikey": "LIBRARY_ABSENT_CHECK"}
    pred = {"compound_name": "methyl myristate", "inchikey": "ZAZKJZBWRNNLDS-UHFFFAOYSA-N", "msi_level": 2, "top3": []}
    assert not pred_match(pred, truth)
    assert not cand_match({"name": "methyl myristate", "inchikey": "ZAZKJZBWRNNLDS-UHFFFAOYSA-N"}, truth)
    m = eval_predictions([pred], [truth], [2.0])
    assert m["wrong_called"] == 1 and m["false_id_rate"] == 1.0 and m["false_id_over_total"] == 1.0

def test_abstain_not_false_id():
    truth = {"compound_name": "dodecane", "inchikey": "SNRUBQQJIBEYMU-UHFFFAOYSA-N"}
    pred = {"compound_name": "Unidentified", "inchikey": "", "msi_level": 4, "top3": []}
    m = eval_predictions([pred], [truth], [1.0])
    assert m["abstain_rate"] == 1.0 and m["called"] == 0 and m["false_id_rate"] == 0.0
    t = taxonomy([pred], [truth]); assert t["abstained"] == 1
