import unittest
from backend.app.translator import validate, glossary

SOURCE = ("On the validation set, the reranker did not improve Recall@5 beyond 0.81. "
          "Median latency decreased from 58 ms to 40 ms. We computed the score using "
          "$F_1=2PR/(P+R)$ as in [12].")
RAW = ("在验证集上，重排序器未能将 Recall@5 提高到 0.81 以上。中位延迟从 58 ms 降至 40 ms。"
       "我们按照 [12] 中的方法，使用公式 $F_1=2PR/(P+R)$ 计算得分。")


class TranslationChecks(unittest.TestCase):
    def test_recorded_response(self):
        result = validate(SOURCE, RAW, 277)
        self.assertEqual(result.text, RAW)
        self.assertIn("顺序", result.warnings[0])
        self.assertEqual(glossary(SOURCE), {})
        self.assertEqual(glossary(SOURCE, {"reranker":"重排序器","absent":"无"}), {"reranker":"重排序器"})

    def test_reject_changed_details(self):
        for bad in (RAW.replace("40 ms",""), RAW+" [12]", RAW+" 99",
                    RAW.replace("58 ms","58 s"), RAW.replace("2PR","3PR"),
                    RAW.replace("0.81","0.18"), RAW.replace("[12]","[13]")):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError,"detail_changed"):
                validate(SOURCE,bad,None)

    def test_reordering_is_a_review_flag(self):
        source = "Method A scored 72%, while method B scored 90%."
        natural = "方法 B 得分 90%，方法 A 则为 72%。"
        self.assertIn("顺序", validate(source, natural, None).warnings[0])
        self.assertTrue(validate(SOURCE, RAW.replace("58 ms 降至 40 ms","40 ms 降至 58 ms"), None).warnings)
        self.assertFalse(validate("Latency: 58 ms.", "延迟为 58ms。", None).warnings)

    def test_semantic_hints(self):
        result = validate(SOURCE, RAW.replace("未能", "").replace("Recall@5","Other@5"), None)
        self.assertIn("请核对否定含义", result.warnings)
        self.assertTrue(any("Recall@5" in warning for warning in result.warnings))
        self.assertFalse(validate("The reranker improved.", "重排模型有所改善。", None).warnings)
