"""The S3 tool bundle path is gone; the Bastion boots the baked AMI instead.

Only the dated design notes (docs/2026-09-06-*.md) and docs/superpowers/ keep the
old names, as history. Anything else that still mentions them - a tfvars input, a
runbook step, a workflow operation - points a person at a path that no longer exists.
"""
from fnmatch import fnmatch
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SELF = Path(__file__).resolve().relative_to(ROOT).as_posix()
REMOVED = ['bastion_tools_bundle', 'bastion_tools_bucket', 'bastion_tools.py', 'bundle-tools']
# The dated note's heading slug; a link to it sends the reader to the removed procedure.
BUNDLE_SECTION = '## NAT 없는 Bastion 도구 설치'
BUNDLE_ANCHOR = '#nat-없는-bastion-도구-설치'
AMI_LINK = re.compile(r'\]\(([^)#]*00-bootstrap/README\.md)#bastion-ami\)')


def historical(name):
    path = PurePosixPath(name)
    return (str(path.parent) == 'docs' and fnmatch(path.name, '2026-09-06-*.md')) or name.startswith('docs/superpowers/')


def current_files():
    listing = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, check=True, capture_output=True).stdout
    for name in listing.decode('utf-8').split('\0'):
        # A tracked file deleted in the working tree has nothing left to mention.
        if name and name != SELF and not historical(name) and (ROOT / name).is_file():
            yield name, (ROOT / name).read_bytes()


class NoBundleReferenceTests(unittest.TestCase):
    def test_no_current_file_mentions_the_removed_bundle_path(self):
        found = [(name, term) for name, content in current_files()
                 for term in REMOVED if term.encode('utf-8') in content]
        self.assertEqual(found, [])

    def test_no_current_file_links_to_the_removed_bundle_procedure(self):
        found = [name for name, content in current_files() if BUNDLE_ANCHOR.encode('utf-8') in content]
        self.assertEqual(found, [])

    def test_tfvars_inputs_carry_the_pinned_ami(self):
        pinned = json.loads((ROOT / 'deployment/prod.json').read_text(encoding='utf-8'))['bastion_ami_id']
        for name, expected in [('deployment/prod.tfvars', pinned),
                               ('environments/prod/terraform.tfvars.example', ''),
                               ('environments/dev/terraform.tfvars.example', '')]:
            # infra #46 deletes these hand-edited inputs; once gone there is nothing to keep in step.
            if not (ROOT / name).is_file():
                continue
            with self.subTest(file=name):
                text = (ROOT / name).read_text(encoding='utf-8')
                self.assertEqual(re.findall(r'^bastion_ami_id\s*=\s*"([^"]*)"\s*$', text, re.M), [expected])

    def test_runbook_and_dated_note_point_to_the_bastion_ami_section(self):
        readme = (ROOT / '00-bootstrap/README.md').read_text(encoding='utf-8')
        self.assertIn('\n## Bastion AMI\n', readme)

        runbook = ROOT / 'docs/terraform-deployment.md'
        note = ROOT / 'docs/2026-09-06-data-completion.md'
        section = note.read_text(encoding='utf-8').split(BUNDLE_SECTION + '\n', 1)[1]
        first_line = next(line for line in section.splitlines() if line.strip())
        for doc, text in [(runbook, runbook.read_text(encoding='utf-8')), (note, first_line)]:
            with self.subTest(doc=doc.name):
                targets = AMI_LINK.findall(text)
                self.assertTrue(targets, 'no link to 00-bootstrap/README.md#bastion-ami')
                for target in targets:
                    self.assertEqual((doc.parent / target).resolve(), (ROOT / '00-bootstrap/README.md').resolve())


if __name__ == '__main__':
    unittest.main()
