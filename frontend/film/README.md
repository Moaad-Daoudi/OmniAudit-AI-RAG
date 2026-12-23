# The landing page film

One continuous camera move through an archive hall, scrubbed by scrolling. Everything is built by code with
[Blender](https://www.blender.org) (free, 5.x) and ffmpeg: no downloaded model, no paid service.

```powershell
doc_service\.venv\Scripts\python.exe frontend\film\pages.py C:\film
blender -b --factory-startup -P frontend\film\monde.py -- C:\film 1-481 1920 32
blender -b --factory-startup -P frontend\film\monde.py -- C:\film 1-481 720 32 haut
python frontend\film\assembler.py C:\film
```

1. `pages.py` prints the real demo documents and runs the document service on them, so every frame drawn around a value sits where the service read it.
2. `monde.py` builds the hall and renders it. The camera stops at frames 1, 121, 241, 361 and 481, one per chapter of `src/Landing.tsx`. An interrupted render resumes where it stopped.
3. `assembler.py` writes the two films and the still images to `public/film`.
