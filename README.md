# Paint Guesser

A simple, responsive Django website starter using SQLite.

The home page lets players create a lobby with a six-character password, select 2, 3, or 4 turns per player, or join an existing lobby. At the start of the game and whenever the drawer rotation returns to the first player, the lobby votes on a modifier: regular drawing, a hidden board for the drawer, a brush color that changes every five seconds, or Paintlock, which locks each drawing turn to one random color. The poll closes when everyone votes or after 15 seconds; ties and no votes select regular drawing. Each drawing turn lasts two minutes. Players rotate as drawer; each guesser can score once per turn, earning points equal to the seconds remaining, while the timer keeps running for everyone else. A final podium shows the top three. The shared whiteboard has a pencil, eraser, fill bucket, filled square and circle, brush-size control, and eight colors. Lobby and game data are stored in the local SQLite database and synced between players by polling.

## Run locally

From the project folder in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open <http://127.0.0.1:8000/> in your browser. Django uses the included SQLite database configuration; the local `db.sqlite3` file is created by `migrate` and is ignored by Git.

## Customize the site

- Change page text and sections in `website\templates\website\home.html`.
- Change colors, fonts, spacing, and responsive layout in `static\website\site.css`.
- Edit the 150-word noun list in `website\words.py`. A secret word is chosen for each drawing turn.
- Change URL routes in `paint_guesser\urls.py` and page behavior in `website\views.py`.

To use Django's built-in admin, run `python manage.py createsuperuser`, start the server, then visit <http://127.0.0.1:8000/admin/>.

This is a development starter. Before deploying publicly, set a private `DJANGO_SECRET_KEY` environment variable, set `DEBUG = False`, and configure `ALLOWED_HOSTS`.
