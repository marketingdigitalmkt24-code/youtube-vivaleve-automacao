import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from generate_thumbnail import make_thumbnail


class ThumbnailGenerationTests(unittest.TestCase):
    def test_creates_valid_1280x720_jpeg_from_video_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "source.mp4"
            target = root / "thumbnail.jpg"

            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "color=c=green:s=640x360:r=25",
                    "-t", "1", "-pix_fmt", "yuv420p", str(video),
                ],
                check=True,
            )
            make_thumbnail(video, "Sopa Cremosa de Brócolis", target)

            self.assertTrue(target.is_file())
            with Image.open(target) as image:
                self.assertEqual(image.size, (1280, 720))
                self.assertEqual(image.format, "JPEG")


if __name__ == "__main__":
    unittest.main()
