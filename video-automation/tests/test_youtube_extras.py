import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
sys.path.insert(0, str(ROOT / "affiliate"))

import youtube_extras  # noqa: E402
from title_style import catchy_title  # noqa: E402


class PlaylistChoiceTest(unittest.TestCase):
    def title(self, name, metadata=None):
        return [t for t, _ in youtube_extras.playlists_for(metadata or {}, name)]

    def test_dish_type_picks_playlist(self):
        self.assertEqual(self.title("Salada de Atum com Milho"), ["Receitas de Salada Fácil | VivaLeve"])
        self.assertEqual(self.title("Suco de Pera com Uva"), ["Sucos, Vitaminas e Smoothies Fáceis | VivaLeve"])
        self.assertEqual(self.title("Sopa de Legumes com Frango"), ["Sopas e Caldos Caseiros | VivaLeve"])
        self.assertEqual(self.title("Tapioca Proteica com Ovos"), ["Receitas para o Café da Manhã | VivaLeve"])
        # O tipo do prato (antes de "com") vence o ingrediente.
        self.assertEqual(self.title("Bife Acebolado com Chuchu"), ["Almoço e Jantar Fácil | VivaLeve"])

    def test_open_recipe_also_goes_to_free_playlist(self):
        titles = self.title("Salada de Grão-de-Bico", {"content_type": "open_recipe"})
        self.assertEqual(titles[0], "Receitas Completas Grátis | VivaLeve")
        self.assertEqual(len(titles), 2)

    def test_disabled_without_scope_never_calls_api(self):
        with mock.patch.object(youtube_extras, "manage_credentials", return_value=None):
            with mock.patch.object(youtube_extras, "add_to_playlists") as add:
                youtube_extras.apply_extras("vid", Path("x.mp4"), {}, "Salada")
                add.assert_not_called()

    def test_upload_token_is_used_only_if_it_has_the_scope(self):
        env = {"YOUTUBE_REFRESH_TOKEN": "r", "YOUTUBE_CLIENT_ID": "c", "YOUTUBE_CLIENT_SECRET": "s",
               "YOUTUBE_MANAGE_REFRESH_TOKEN": ""}
        upload_only = {"https://www.googleapis.com/auth/youtube.upload"}
        with mock.patch.dict("os.environ", env):
            with mock.patch.object(youtube_extras, "granted_scopes", return_value=upload_only):
                self.assertIsNone(youtube_extras.manage_credentials())
            with mock.patch.object(youtube_extras, "granted_scopes",
                                   return_value=upload_only | {youtube_extras.MANAGE_SCOPE}):
                self.assertEqual(youtube_extras.manage_credentials(), ("r", "c", "s"))

    def test_manage_secret_wins_without_checking_upload_token(self):
        env = {"YOUTUBE_MANAGE_REFRESH_TOKEN": "m", "YOUTUBE_CLIENT_ID": "c", "YOUTUBE_CLIENT_SECRET": "s"}
        with mock.patch.dict("os.environ", env):
            with mock.patch.object(youtube_extras, "granted_scopes") as scopes:
                self.assertEqual(youtube_extras.manage_credentials()[0], "m")
                scopes.assert_not_called()

    def test_api_errors_are_only_warnings(self):
        youtube = mock.Mock()
        youtube.playlists.return_value.list.return_value.execute.side_effect = RuntimeError("quota")
        youtube_extras.add_to_playlists(youtube, "vid", {}, "Salada de Atum")  # não levanta


class HorizontalTitleTest(unittest.TestCase):
    def test_horizontal_uses_ingredients_not_rapida(self):
        title = catchy_title("Sopa de Legumes", ["cenouras", "chuchu", "sal"], vertical=False)
        self.assertEqual(title, "Sopa de Legumes 🍲 Com Cenouras e Chuchu | VivaLeve")
        self.assertNotIn("Rápida", title)

    def test_horizontal_without_extras_falls_back_to_receita_facil(self):
        self.assertEqual(catchy_title("Panqueca de Banana", [], vertical=False),
                         "Panqueca de Banana 🥞 Receita Fácil | VivaLeve")


if __name__ == "__main__":
    unittest.main()
