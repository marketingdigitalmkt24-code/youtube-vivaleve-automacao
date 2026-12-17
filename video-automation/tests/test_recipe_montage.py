import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"cloud"))
from recipe_preview import preview_actions
from sales_copy import lightning_narration
from viral_edit import viral_overlays
from generate_slideshow import order_clips_for_short

class RecipeMontage(unittest.TestCase):
    def test_actual_steps(self):
        recipe = dict(title="Panqueca de banana", ingredients=["1 banana","2 ovos","aveia"],
                      preparation="Amasse a banana. Misture os ovos. Doure na frigideira.")
        self.assertEqual(preview_actions(recipe),["Amasse","Misture","Doure"])
        self.assertFalse(preview_actions({"preparation":"Não asse. Não frite."}))
        for platform,cta in [("facebook","descrição"),("instagram","bio"),("youtube","canal")]:
            voice=lightning_narration(recipe,platform)
            self.assertIn("Amasse, misture e doure",voice)
            self.assertIn(cta,voice)
        with tempfile.TemporaryDirectory() as tmp:
            cards=viral_overlays(recipe,12,Path(tmp),(1080,1920),"demo",None,"LINK NA BIO",
                                 [{"text":"Amasse","start":5.1},{"text":"Receita","start":9.3}])
            self.assertEqual(cards[2]["start"],5.1)
            self.assertEqual(cards[-1]["start"],9.3)
            self.assertEqual(len(cards),6)
            for a,b in zip(cards,cards[1:]):
                self.assertEqual(a["end"],b["start"])
                self.assertGreater(a["end"]-a["start"],.8)

    def test_dish_over_search_guess(self):
        clips,_=order_clips_for_short(["dish","prep","egg"],[{"story_role":"finished_dish"},
            {"title":"served bowl"},{"story_role":"ingredient"}])
        self.assertEqual(clips,["egg","prep","dish"])
