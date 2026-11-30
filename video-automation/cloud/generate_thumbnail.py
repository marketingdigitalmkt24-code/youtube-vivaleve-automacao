import argparse, json, os, re, shutil, subprocess, tempfile
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W,H=1280,720
BOLD="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
def font(size): return ImageFont.truetype(BOLD,size)
def make_thumbnail(video,title,output):
    with tempfile.TemporaryDirectory() as td:
        frame=Path(td)/"frame.jpg"
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
            capture_output=True, text=True, check=True
        )
        duration = max(0.1, float(probe.stdout.strip() or 0.1))
        candidates = []
        # Sample throughout the video and choose the cleanest frame, avoiding
        # opening title cards, baked-in source labels and subtitle-heavy moments.
        for index, fraction in enumerate((0.18, 0.30, 0.42, 0.55, 0.68, 0.82, 0.92)):
            candidate = Path(td) / f"frame-{index}.jpg"
            at = max(0.05, min(duration - 0.05, duration * fraction))
            result = subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", str(at), "-i", str(video),
                 "-map", "0:v:0", "-frames:v", "1", "-q:v", "2", str(candidate)],
                capture_output=True, text=True
            )
            if result.returncode != 0 or not candidate.exists() or candidate.stat().st_size == 0:
                continue
            text_count = 999
            if shutil.which("tesseract"):
                ocr = subprocess.run(["tesseract", str(candidate), "stdout", "--psm", "11"],
                                     capture_output=True, text=True)
                if ocr.returncode == 0:
                    words = re.findall(r"[A-Za-zÀ-ÿ]{2,}", ocr.stdout or "")
                    text_count = len(words)
                    if re.search(r"\b(?:USDA|YouTube|TikTok|Instagram|Facebook|Watermark|Gastronomic|CACFP|Agriculture|Nutrition)\b", ocr.stdout or "", re.I):
                        text_count += 100
            else:
                text_count = 0
            candidates.append((text_count, index, candidate))
        if not candidates:
            raise RuntimeError("Could not extract any usable thumbnail frame from generated MP4.")
        _, _, best = min(candidates, key=lambda item: (item[0], item[1]))
        frame.write_bytes(best.read_bytes())
        photo=Image.open(frame).convert("RGB")
        bg=photo.resize((W,H),Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(24))
        bg=Image.blend(bg,Image.new("RGB",(W,H),(7,35,23)),0.67)
        photo.thumbnail((650,570),Image.Resampling.LANCZOS)
        bg.paste(photo,(650+(600-photo.width)//2,90+(570-photo.height)//2))
    draw=ImageDraw.Draw(bg)
    draw.rounded_rectangle((42,38,330,110),radius=20,fill=(250,250,244))
    draw.text((65,48),"VivaLeve",font=font(42),fill=(30,112,66))
    draw.rounded_rectangle((38,145,655,670),radius=30,fill=(10,54,34),outline=(105,170,105),width=5)
    size=62
    while size>40:
        f=font(size); lines=[]; line=""
        for word in title.upper().split():
            candidate=(line+" "+word).strip()
            if draw.textbbox((0,0),candidate,font=f)[2] <= 545: line=candidate
            else:
                if line: lines.append(line)
                line=word
        if line: lines.append(line)
        if len(lines)<=5: break
        size-=4
    y=max(185,300-(len(lines)*size*0.62))
    for i,line in enumerate(lines[:5]):
        draw.text((82,y),line,font=f,fill=(255,211,65) if i==len(lines)-1 else (255,255,250),stroke_width=2,stroke_fill=(0,20,10))
        y+=int(size*1.23)
    draw.rounded_rectangle((82,575,480,630),radius=16,fill=(30,112,66))
    draw.text((112,582),"RECEITA FÁCIL",font=font(28),fill="white")
    draw.rounded_rectangle((675,78,1250,645),radius=28,outline="white",width=5)
    bg.save(output,"JPEG",quality=93,optimize=True)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--directory",type=Path,required=True)
    ap.add_argument("--date",default=os.environ.get("VIDEO_DATE") or datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat())
    ap.add_argument("--slot",type=int,default=int(os.environ["VIDEO_SLOT"]) if os.environ.get("VIDEO_SLOT","").isdigit() else None)
    a=ap.parse_args()
    day_dir=a.directory / a.date
    candidates=[]
    for video in day_dir.glob("*.mp4"):
        metadata_path=video.with_suffix(".json")
        if not metadata_path.is_file():
            continue
        try:
            metadata=json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if a.slot is None or metadata.get("slot")==a.slot:
            candidates.append((video,metadata))
    if len(candidates)!=1:
        raise SystemExit(f"Expected exactly one MP4 for date={a.date} slot={a.slot}; found {len(candidates)}")
    video,meta=candidates[0]
    output=video.with_suffix(".jpg")
    make_thumbnail(video,meta["title"],output)
    print("THUMBNAIL_CREATED",output)
if __name__=="__main__": main()
