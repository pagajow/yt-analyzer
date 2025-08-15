# 🎯 Purpose & Philosophy

The **YT Analyzer** application is built to help **YouTube creators** — especially those running **small or growing channels** — analyze which video formats and thumbnails perform best in their niche.

The core idea is **reverse-engineering success**:
- Identify as many channels as possible within a target niche that are already performing well.
- Download **detailed statistics** for their channels and videos.
- Discover **patterns** in formats, video lengths, publishing schedules, and thumbnail styles that attract the most engagement.

---

## 🛠 How It Works

1. **Input**  
   - The user prepares a list of **custom YouTube channel URLs** in the format:
     ```
     https://www.youtube.com/@ChannelName
     ```
   - It is recommended to collect at least **30 channel URLs** in a niche for a meaningful analysis.

2. **API Access**  
   - The app uses the **YouTube Data API v3** to fetch:
     - Channel-level statistics (subscribers, total views, etc.)
     - Data for all videos on each channel (views, likes, comments, publish date, duration).
   - **Important**:  
     You must create your **own YouTube API key** via the [Google Developer Console](https://console.cloud.google.com/) and enable the YouTube Data API v3.
       - The API is free up to a daily quota limit, which is more than enough for analyzing a single niche per day.
       - The API key will be stored **in plain text** in the database — this app is designed for local use only.

3. **Data Collection**  
   - The application queues data collection jobs via **Redis + RQ** to handle API calls efficiently.
   - All channel and video data is stored in the database as **collections** for later filtering and sorting.

4. **Filtering & Analysis**  
   - Once the data is collected, videos can be filtered by:
     - Duration
     - Publish date
     - View count
     - Engagement ratios:
       - **Views / Subscribers**
       - **Comments / Views**
       - **Likes / Views**
   - Sorting and filtering allow you to quickly spot:
     - Repeatable **video formats**
     - **Thumbnail styles** that consistently perform well
     - **Content ideas** that attract above-average attention.

---

### ⚠️ Important Notes
- **No authentication**: There is no login or user account system — this is intended for **personal/local use**.
- **API key safety**: API keys are stored in plain text; do not share your running instance or database with others.
- **Deployment**: Designed to run locally via **Docker** (either in DEV mode for development or PROD mode for production-like use).
- **Persistence**: All collected data is stored in the app’s database; static and media files are stored in Docker volumes.

---

### 💡 Philosophy
This tool is for **data-driven creativity**.  
Instead of guessing what works, it enables creators to:
- **Research competitors** in their niche
- Identify proven formats
- Improve thumbnails and titles based on measurable success
- Save time by focusing on strategies that have been **statistically validated** in their field.



## 🏗 Application Architecture

### Overview
The **YT Analyzer** application is a Django-based web platform designed for analyzing YouTube data via the YouTube Data API.  
It uses a modular architecture that separates core services into independent containers, ensuring scalability, easier debugging, and production readiness.

### Components
1. **Django Web App (`web` service)**  
   - Framework: **Django**  
   - Language: **Python 3.13**  
   - Serves HTML templates, REST API endpoints, and integrates with the YouTube Data API.  
   - Handles user requests, processes background jobs via Redis Queue (RQ), and stores static/media files.  
   - In production, served via **Gunicorn** behind **Nginx**.

2. **Background Worker (`worker` service)**  
   - Runs **RQ (Redis Queue)** workers.  
   - Executes long-running or asynchronous tasks (e.g., fetching video statistics, processing data).  
   - Shares the same application code with the web service but runs as an independent process.

3. **Redis (`redis` service)**  
   - In-memory data store for queuing tasks between Django and the worker service.

4. **Nginx (`nginx` service, production only)**  
   - Acts as a reverse proxy and static file server.  
   - Forwards requests to Gunicorn (Django) and serves `/static/` and `/media/` files directly from Docker volumes.  
   - Custom configuration is mounted from `nginx/nginx.conf`.

### Data Storage
- **Database**: SQLite (DEV) / PostgreSQL-ready (PROD-ready with `libpq-dev` installed).  
- **Static files**: Served from `static_data` Docker volume after running `collectstatic`.  
- **Media files**: Stored in `media_data` Docker volume (persistent across container restarts).  

### Environment Management
- **Development**:
  - `.env.dev` for local and Docker DEV runs.  
  - Mounted project source (`.:/app`) for hot-reloading.
- **Production**:
  - `.env.prod` for secure keys and configuration.  
  - Static and media files stored in Docker-managed volumes.

### Deployment Modes
- **Local Development (venv)** — Simple run via `python manage.py runserver`.
- **Docker Development** — Live reload with shared project folder, using `docker-compose.dev.yml`.
- **Docker Production** — Optimized build with Gunicorn + Nginx, using `docker-compose.prod.yml`.

### Technologies & Tools
- **Backend**: Django, Gunicorn (PROD), Django-RQ, Redis  
- **API Integration**: YouTube Data API (via `google-api-python-client`)  
- **Task Queue**: Redis + RQ  
- **Web Server (PROD)**: Nginx  
- **Containerization**: Docker & Docker Compose  
- **Environment Management**: python-dotenv, `.env` files  
- **Static/Media Handling**: Django staticfiles, Docker volumes

---

**Key Design Principles**:
- **Separation of Concerns**: Different services for web, worker, and proxy.  
- **Environment-specific configs**: `.env.dev` and `.env.prod` keep settings clean and secure.  
- **Persistent Data**: Docker volumes ensure media/static survive container rebuilds.  
- **Production-ready stack**: Gunicorn + Nginx for high performance and security.


### 📦 Installed Python Packages

**Core:**
- Django
- python-dotenv
- requests
- redis
- django-rq
- google-api-python-client
- gunicorn

**Dev tools:**
- pip (latest version)

---

# How to run ans use the app.

## 1 Development — Local (venv)

**Requirements:**
- Python 3.13+
- Redis (local or in Docker)
- Virtualenv (`python -m venv venv`)


```bash
# Clone repo
git clone https://github.com/your-user/yt-analyzer.git
cd yt-analyzer

# Create & activate virtual env
python -m venv venv
source venv/bin/activate   # Linux/Mac
venv\Scripts\activate      # Windows

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt

# Run migrations & start dev server
python manage.py migrate
python manage.py runserver
```

**Create an `.env` file in the project root with:**
```env
SECRET_KEY=your-secure-production-key
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1
RQ_REDIS_URL=redis://redis:6379/0
DJANGO_SETTINGS_MODULE=project.settings
```

💡 Generate a secure key for SECRET_KEY with:
```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

## 2 Development — Docker
```bash
# Clone repo
git clone https://github.com/your-user/yt-analyzer.git
cd yt-analyzer
```

**Create an `.env.dev` file in the project root with:**
```env
SECRET_KEY=your-secure-production-key
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1
RQ_REDIS_URL=redis://redis:6379/0
DJANGO_SETTINGS_MODULE=project.settings
```

```bash
# 1. Build images
docker compose -f docker-compose.dev.yml build

# 2. Create containers
docker compose -f docker-compose.dev.yml create

# 3. Start containers
docker compose -f docker-compose.dev.yml start

# OR: all-in-one
docker compose -f docker-compose.dev.yml up --build

# Access app at:
http://localhost:8000
```


## 3 Production — Docker
```bash
# Clone repo
git clone https://github.com/your-user/yt-analyzer.git
cd yt-analyzer
```

**Create an `.env.prod` file in the project root with:**
```env
SECRET_KEY=your-secure-production-key
DEBUG=False
ALLOWED_HOSTS=localhost,127.0.0.1,example.com,www.example.com
RQ_REDIS_URL=redis://redis:6379/0
DJANGO_SETTINGS_MODULE=project.settings
```

```bash
# 1. Build images
docker compose -f docker-compose.prod.yml build

# 2. Create containers
docker compose -f docker-compose.prod.yml create

# 3. Start containers (detached mode)
docker compose -f docker-compose.prod.yml start

# OR: all-in-one
docker compose -f docker-compose.prod.yml up --build -d

# App will be served via Nginx on port 80
```



## 🛠 Useful Docker Commands

**🔹 Build & run (development)**
```bash
docker compose -f docker-compose.dev.yml up --build
````

**🔹 Build & run (production, detached mode)**

```bash
docker compose -f docker-compose.prod.yml up --build -d
```

**🔹 Stop all containers**

```bash
docker compose -f docker-compose.dev.yml down
docker compose -f docker-compose.prod.yml down
```

**🔹 Stop + remove volumes (⚠ deletes DB and uploaded files)**

```bash
docker compose -f docker-compose.prod.yml down -v
```

**🔹 List running containers**

```bash
docker ps
```

**🔹 List all containers (including stopped)**

```bash
docker ps -a
```

**🔹 View container logs**

```bash
docker logs <container_name>
```

**🔹 Access a container shell**

```bash
docker exec -it <container_name> sh
```

**🔹 Show volumes**

```bash
docker volume ls
```

**🔹 Inspect a volume**

```bash
docker volume inspect <volume_name>
```

**🔹 Remove unused data (images, volumes, networks)**

```bash
docker system prune -a
```
> ⚠ Be careful — this removes all unused containers, images, and volumes.

