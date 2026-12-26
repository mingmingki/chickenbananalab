import json
import math
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html


def _module_functions(html, start_marker, signatures):
    """Functions of one IIFE module, found after its start marker (names repeat across modules).

    A function ends at the closing brace on its own indentation; counting braces
    fails here because the modules' regexes contain "{" and "}".
    """
    begin = html.index(start_marker)
    out = []
    for sig in signatures:
        at = html.index(sig, begin)
        line_start = html.rfind("\n", 0, at) + 1
        first = html[line_start:html.index("\n", at)]
        if first.count("{") == first.count("}"):
            out.append(first)
            continue
        close = "\n" + html[line_start:at] + "}"
        out.append(html[line_start:html.index(close, at) + len(close)])
    return "\n".join(out)


def _run(script):
    run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


DEG = math.pi / 180

ROTATION_HARNESS = """
console.log = function(){};
var window = {shapes: %(shapes)s};
var lastStatus = {};
function render(){}
%(helpers)s
applyRotationFromDxf(%(dxf)s);
process.stdout.write(JSON.stringify(window.shapes.map(function(s){ return [s.handle || null, s.rot]; })));
"""

BLOCK_DXF = "\n".join([
    "0", "SECTION", "2", "BLOCKS",
    "0", "BLOCK", "2", "FDN", "10", "0", "20", "0",
    "0", "TEXT", "8", "0", "10", "0", "20", "0", "40", "100", "1", "F1", "50", "0",
    "0", "ENDBLK",
    "0", "ENDSEC",
    "0", "SECTION", "2", "ENTITIES",
    "0", "INSERT", "8", "0", "2", "FDN", "10", "1000", "20", "0", "50", "90",
    "0", "ENDSEC", "0", "EOF", ""])


@skipUnless(NODE, "node is required to execute the CAD editor modules")
class CadBlockTextParentRotationTests(SimpleTestCase):
    """CBL_BLOCK_TEXT_PARENT_ROTATION_FIX_V7_1 rotates only texts that came out of that block."""

    def apply(self, shapes):
        helpers = _module_functions(_html(), "CBL_BLOCK_TEXT_PARENT_ROTATION_FIX_V7_1_START", [
            "function num(v,d){", "function first(p, code, d){", "function vals(p, code){", "function add(p, code, val){",
            "function cleanText(t){", "function decodeMplus(s){", "function readEntity(lines, i){",
            "function parseDxfTextBlocks(dxf){", "function worldPoint(ins, b, t){", "function dist2(a,b){",
            "function ntext(t){", "function applyRotationFromDxf(dxf){"])
        out = _run(ROTATION_HARNESS % {"shapes": json.dumps(shapes), "dxf": json.dumps(BLOCK_DXF), "helpers": helpers})
        return {h: rot for h, rot in out}

    def test_block_text_gets_the_insert_rotation(self):
        rot = self.apply([{"handle": "B1", "type": "text", "text": "F1", "x": 1000, "y": 0, "rot": 0, "cblBlockName": "FDN"}])
        self.assertAlmostEqual(rot["B1"], 90 * DEG)

    def test_model_space_text_with_the_same_content_is_left_alone(self):
        # A model-space TEXT "F1" next to the insert is not the block's text.
        rot = self.apply([{"handle": "36CB8", "type": "text", "text": "F1", "x": 1000, "y": 5, "rot": 0, "cblBlockName": ""}])
        self.assertEqual(rot["36CB8"], 0)

    def test_block_text_still_wins_over_a_nearer_model_space_text(self):
        rot = self.apply([
            {"handle": "36CB8", "type": "text", "text": "F1", "x": 1000, "y": 0, "rot": 0, "cblBlockName": ""},
            {"handle": "B1", "type": "text", "text": "F1", "x": 1000, "y": 40, "rot": 0, "cblBlockName": "FDN"},
        ])
        self.assertEqual(rot["36CB8"], 0)
        self.assertAlmostEqual(rot["B1"], 90 * DEG)
