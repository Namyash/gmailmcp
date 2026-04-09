"""Root entry point — delegates to app.main.

Run modes:
    python main.py              → web UI  (http://127.0.0.1:8000)
    python main.py --cli        → terminal chat loop
    python main.py --desktop    → Tkinter desktop UI
"""

from app.main import main

if __name__ == "__main__":
    main()
