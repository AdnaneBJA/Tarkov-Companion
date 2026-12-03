import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wiki_guides as wg  # noqa: E402

IMG = "https://static.wikia.nocookie.net/escapefromtarkov_gamepedia/images/8/8a/{}.png/revision/latest?cb=1"
PAGE = f"""
<h2><span class="mw-headline" id="Objectives">Objectives</span></h2><p>ignored</p>
<h2><span class="mw-headline" id="Guide">Guide</span><span class="mw-editsection"><span class="mw-editsection-bracket">[</span><a href="x">e</a><span class="mw-editsection-bracket">]</span></span></h2>
<table class="wikitable"><tr><td><a href="/wiki/Item" title="Item"><img src="icon.png"/></a> Quest item</td></tr></table>
<p>Find the &quot;lab&quot; on <a href="/wiki/Lighthouse">Lighthouse</a>.</p>
<li style="display: inline-block;"><ul class="gallery mw-gallery-packed">
  <li class="gallerybox"><div class="thumb"><span><a href="{IMG.format('Map')}" class="mw-file-description image" title="Lab marked on map"><img alt="Lab marked on map" src="s"/></a></span></div>
  <div class="gallerytext">Lab marked on map</div></li>
</ul></li>
<h3><span class="mw-headline" id="Spawn">First spawn</span><span class="mw-editsection"><span class="mw-editsection-bracket">[</span><a href="x">edit</a><span class="mw-editsection-bracket">]</span></span></h3>
<p>On the desk.</p>
<ul class="gallery"><li class="gallerybox"><a href="{IMG.format('Desk')}" class="mw-file-description image"><img alt="" src="s"/></a></li>
<li class="gallerybox"><a href="{IMG.format('Map')}" class="mw-file-description image" title="dup"><img src="s"/></a></li></ul>
<h2><span class="mw-headline" id="Rewards">Rewards</span></h2><p>not in guide</p>
"""


class TestParseGuide(unittest.TestCase):
    def test_blocks_keep_wiki_order(self):
        g = wg.parse_guide(wg.guide_section(PAGE))
        self.assertEqual([im["caption"] for im in g["images"]], ["Lab marked on map", ""])
        self.assertEqual(g["blocks"], [
            ["p", 'Find the "lab" on Lighthouse.'],
            ["img", 0],
            ["h", "First spawn"],
            ["p", "On the desk."],
            ["img", 1],
        ])

    def test_no_guide_section(self):
        self.assertEqual(wg.guide_section("<h2><span class='mw-headline' id='Rewards'>R</span></h2>"), "")
        self.assertEqual(wg.parse_guide(""), {"blocks": [], "images": []})

    def test_second_guide_heading(self):
        # From Hand to Hand: the first "Guide" only holds the items table, the pictures are under "Guide_2"
        page = ('<h2><span class="mw-headline" id="Guide">Guide</span></h2><table><tr><td>items</td></tr></table>'
                '<h2><span class="mw-headline" id="Guide_2">Guide</span></h2><p>Lab in the containers.</p>'
                f'<a href="{IMG.format("Lab")}" class="mw-file-description image" title="Lab"><img src="s"/></a>'
                '<h2><span class="mw-headline" id="See_also">See also</span></h2><p>no</p>')
        g = wg.parse_guide(wg.guide_section(page))
        self.assertEqual(g["blocks"], [["p", "Lab in the containers."], ["img", 0]])

    def test_requirements_with_pictures(self):
        # Stick to It: no Guide section, the unlock pictures are under "Requirements"
        req = ('<h2><span class="mw-headline" id="Requirements">Requirements</span></h2><p>Use the intercom.</p>'
               f'<a href="{IMG.format("Intercom")}" class="mw-file-description image" title="Intercom"><img src="s"/></a>'
               '<h2><span class="mw-headline" id="Objectives">Objectives</span></h2>')
        g = wg.parse_guide(wg.guide_section(req))
        self.assertEqual(g["blocks"], [["h", "How to unlock this quest"], ["p", "Use the intercom."], ["img", 0]])
        g = wg.parse_guide(wg.guide_section(req + PAGE))
        self.assertEqual(g["blocks"][:4], [["h", "How to unlock this quest"], ["p", "Use the intercom."],
                                           ["img", 0], ["h", "Guide"]])
        # text-only requirements ("reach level 10") are left out
        text_only = '<h2><span class="mw-headline" id="Requirements">R</span></h2><p>Level 10</p><h2>'
        self.assertEqual(wg.parse_guide(wg.guide_section(text_only))["blocks"], [])

    def test_helpers(self):
        self.assertEqual(wg.page_from_url("https://escapefromtarkov.fandom.com/wiki/Gunsmith_-_Part_1"),
                         "Gunsmith_-_Part_1")
        self.assertIn("/scale-to-width-down/1280", wg._scaled(IMG.format("Map")))
        self.assertEqual(wg._file_name(IMG.format("Drug Lab"), "image/webp"), "Drug_Lab.webp")


if __name__ == "__main__":
    unittest.main()
