"""Offline replay of the two authorized S1/S2 responses and controlled decision cases."""
from unittest import TestCase
from backend.app.compare import checked, judge, CONDITIONS

TEXTS = ["On split S1, accuracy increased from 78% to 81% with augmentation.",
         "We report 84% accuracy on split S2. No ablation was conducted."]
REPLIES = ['{"facts":[{"field":"result","value":"81% with augmentation","evidence":"E1.1"}]}',
           '{"facts":[{"field":"ablation","value":"No ablation was conducted.","evidence":"E1.1"}]}']


def paper(method, value, direction="higher is better"):
    fields = dict(task="classification", method=method, dataset="demo", split="test",
                  metric="accuracy", definition="correct / total", direction=direction,
                  protocol="single run", budget="10 epochs", result=value)
    return dict(status="ok", facts=[dict(field=k,value=v,quote=v) for k,v in fields.items()])


class ComparisonChecks(TestCase):
    def test_replay(self):
        papers = []
        for i,raw in enumerate(REPLIES):
            sources = {"E1.1":dict(excerpt=TEXTS[i],page=4+2*i,paragraph=2-i,heading="",chunk_id=i)}
            facts, invalid = checked(raw,sources)
            self.assertEqual(invalid,0)
            self.assertTrue(all(f["quote"]==TEXTS[i] for f in facts))
            papers.append(dict(status="ok",facts=facts))
        result = judge(papers)
        self.assertEqual(result["status"],"different")
        self.assertEqual(result["differences"],["split"])
        self.assertIn("未做消融",result["message"])
        self.assertEqual([f["delta_pp"] for f in papers[0]["facts"] if "delta_pp" in f],["3"])
        self.assertEqual([f["value"] for f in papers[1]["facts"] if f["field"]=="result"],["84%"])

    def test_aligned(self):
        result = judge([paper("a","78%"),paper("b","81%")])
        self.assertEqual(result["status"],"comparable")
        self.assertIn("第 2 篇",result["message"])
        self.assertIn("第 1 篇",judge([paper("a","78%","lower is better"),
                                    paper("b","81%","lower is better")])["message"])

    def test_conflict(self):
        a = paper("a","78%")
        self.assertEqual(judge([a,paper("a","81%")])["status"],"conflict")
        a["facts"].append(dict(field="result",value="88%",quote="88%"))
        self.assertEqual(judge([a,paper("b","81%")])["status"],"conflict")

    def test_partial_and_units(self):
        for field in CONDITIONS:
            b = paper("b","84%")
            b["facts"] = [f for f in b["facts"] if f["field"] != field]
            self.assertEqual(judge([paper("a","81%"),b])["status"],"insufficient")
        self.assertEqual(judge([paper("a","81%"),paper("b","0.84")])["status"],"different")

    def test_forged(self):
        self.assertEqual(checked(REPLIES[0],{}),([],1))
        self.assertEqual(checked(REPLIES[0],{"E1.1":dict(excerpt=TEXTS[1])}),([],1))
