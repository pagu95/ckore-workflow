"""context-trim's audit sizes each startup attachment by the part the model reads. Transcripts store some
of it twice (deferred tool names as addedNames and addedLines, connector instructions as addedBlocks and
addedServerInstructions), and sizing the whole record counted them twice (2026-12-18: 14.0k shown for ~7k).

Run: python -I -m unittest discover tests
"""
import importlib.util
import json
import os
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("audit", os.path.join(REPO, "skills/ckore-context-trim/audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class AttachmentSize(unittest.TestCase):
    def test_deferred_tools_count_each_name_once(self):
        lines = ["mcp__00000000-1111-2222-3333-444444444444__get_alert"] * 100
        a = {"type": "deferred_tools_delta", "addedNames": lines, "addedLines": lines, "removedNames": []}
        self.assertEqual(audit.attachment_size(a), len(json.dumps(lines)) // 4)

    def test_connector_instructions_count_the_blocks_only(self):
        blocks = ["## Acme Mail\nThis connector is named Acme Mail. " * 20]
        a = {"type": "mcp_instructions_delta", "addedNames": ["Acme Mail"], "addedBlocks": blocks,
             "addedServerInstructions": ["This connector is named Acme Mail. " * 20]}
        self.assertEqual(audit.attachment_size(a), len(json.dumps(blocks)) // 4)

    def test_skill_listing_counts_the_listing_text(self):
        content = "- ckore-review: The one pre-PR review.\n" * 50
        a = {"type": "skill_listing", "content": content, "names": ["ckore-review"] * 50, "digests": ["x" * 16] * 50}
        self.assertEqual(audit.attachment_size(a), len(json.dumps(content)) // 4)

    def test_other_attachments_count_the_whole_record(self):
        a = {"type": "instructions", "content": "# CLAUDE.md\n" * 40}
        self.assertEqual(audit.attachment_size(a), len(json.dumps(a)) // 4)


if __name__ == "__main__":
    unittest.main()
