# The Bharat Group (Flask)

## Run on your computer
    pip install -r requirements.txt
    python app.py
Open https://the-bharat-group1.onrender.com/

## See enquiries
    flask --app app enquiries

## Put online on Render (free)
1. Upload this folder to a new GitHub repository (the file `render.yaml` is already included).
2. On render.com: New > Blueprint (or New > Web Service) > connect the repository.
3. If you use Web Service: Build command `pip install -r requirements.txt`, Start command `gunicorn app:app`, Instance type Free, and add environment variable SECRET_KEY with a long random value.
4. Deploy. Your site opens on https://<name>.onrender.com

Free plan notes:
- The site sleeps after about 15 minutes without visitors; the first visit after that takes about a minute.
- Local files are deleted on restart, so enquiries.db is not permanent. Use WhatsApp/email for real enquiries or add a hosted database.

## Change before going live
- WHATSAPP, EMAIL, PHONE, ADDRESS and SOCIAL links in app.py
- Real photos: put your photos in static/img/ and use them in the templates
- Steel products in app.py (these are samples)

## Robot guide
static/js/main.js: any link with data-point="steel" or data-point="tech" makes the robots point to it.
Robot drawing: templates/_robot.html

## Structure
- `/` , `/contact` : The Bharat Group site (this Flask app).
- `/steel/...` : The full Bharat Steel website (code in `steel/`, MongoDB, login, cart, admin at `/steel/admin`).
- `/tech/...` : The full Bharat Tech website (code in `tech/`, SQL database, login, Razorpay, AI tools, admin at `/tech/admin`).
- Both are mounted into this app, so there is no redirect to another website. Each keeps its own templates, static files and login cookie.

## Settings (environment variables, see `steel/.env.example` and `tech/.env.example`)
- Shared: `SECRET_KEY`, `SMTP_*` (emails), `FLASK_ENV=production` on the server.
- Steel: `MONGO_URI`, `MONGO_DB`, `STEEL_ADMIN_EMAIL`, `STEEL_ADMIN_PASSWORD`, `WHATSAPP`, `PHONE`, `EMAIL`.
- Tech: `DATABASE_URL` (PostgreSQL on Render), `TECH_ADMIN_EMAIL`, `TECH_ADMIN_PASSWORD`, `SITE_URL`, `WHATSAPP_NUMBER`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `ANTHROPIC_API_KEY`.
- Change the Steel admin password later with `cd steel && python setpassword.py NEWPASSWORD`.

## Notes
- Bharat Tech needs no login for visitors: "Get Free Website" (`/tech/project/new`) and the AI generator (`/tech/generator`) are open. After a request the visitor gets a private status link. The old account pages still exist at `/tech/login` for the admin panel (`/tech/admin`).
- A company switcher button sits inside the navbar of Steel and Tech. Its dropdown shows the logos of The Bharat Group, Steel and Tech, marks the page you are on ("You are here") and links to the others. It is in `steel/templates/_company_switch.html` and `tech/templates/_company_switch.html`.
## official free deploy link on render
<https://the-bharat-group1.onrender.com/>
