"""Run PDF parsing in a separate process. Return metadata only."""
import json
import sys

import pymupdf


def inspect_pdf(path):
    try:
        with pymupdf.open(path) as doc:
            if doc.needs_pass or doc.is_encrypted:
                return {"error": "encrypted_pdf"}
            if not doc.is_pdf or not len(doc) or doc.is_repaired:
                return {"error": "invalid_pdf"}
            if len(doc) > 300:
                return {"error": "too_many_pages"}
            empty = [i for i, page in enumerate(doc, 1) if not page.get_text().strip()]
            return {"pages": len(doc), "empty": empty}
    except (ValueError, RuntimeError, pymupdf.FileDataError):
        return {"error": "invalid_pdf"}


if __name__ == "__main__":
    print(json.dumps(inspect_pdf(sys.argv[1])))
