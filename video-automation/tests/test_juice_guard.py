import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"cloud"))
from video_clips import commons_cooking_title, _recipe_footage_compatible

class JuiceGuard(unittest.TestCase):
    def test_spinach(self):
        ingredients=["spinach","orange"]
        lab="File:Separation of Photosynthetic Pigments by Paper Chromatography.webm"
        self.assertFalse(_recipe_footage_compatible(lab+" mixing spinach","juice",ingredients))
        self.assertFalse(commons_cooking_title("File:Mixing spinach.webm",ingredients,"juice"))
        self.assertFalse(commons_cooking_title("File:Frying spinach.webm",ingredients,"juice"))
        self.assertTrue(commons_cooking_title("File:Blending spinach juice.webm",ingredients,"juice"))
