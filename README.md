# Smart Travel Buddy

> A full-stack travel management platform for planning trips, managing group expenses, handling bookings, and coordinating travel activities.

---

## Overview

Smart Travel Buddy is a web application designed to simplify personal and group travel management. The platform allows users to create trips, manage expenses, split costs automatically, organize bookings, and track itineraries in one place.

Built using Flask and PostgreSQL, the system focuses on automation, usability, and efficient expense management through database triggers and settlement calculations.

---

## Key Features

| Module | Features |
|---|---|
| Authentication | Secure registration and login |
| Trip Management | Create and manage solo/group trips |
| Expense Tracking | Automatic expense splitting and settlements |
| Bookings | Hotel, flight, train, cab, and activity management |
| Itinerary Planning | Organize trip schedules and activities |
| Group Coordination | Add members and manage shared trips |
| Lost & Found | Report and track lost items |
| Reviews | Rate and review completed trips |

---

## Tech Stack

| Category | Technologies |
|---|---|
| Backend | Python, Flask, PostgreSQL |
| Frontend | HTML5, CSS3, Tailwind CSS, JavaScript |
| Database Features | Triggers, SQL Functions, Foreign Keys |
| Tools & Libraries | psycopg2, python-dotenv, Werkzeug |

---

## Project Structure

```bash
travel-buddy/
│
├── db/
├── static/
├── templates/
├── utils/
├── demo/
├── screenshots/
│
├── app.py
├── requirements.txt
├── .env.example
└── README.md
```

---

## Installation & Setup

### 1. Clone the Repository

```bash
git clone https://github.com/Nirupama-Shankar/travel-buddy.git
cd travel-buddy
```

---

### 2. Create Virtual Environment

```bash
python3 -m venv venv
source venv/bin/activate
```

For Windows:

```bash
venv\Scripts\activate
```

---

### 3. Install Dependencies

```bash
pip install flask psycopg2-binary python-dotenv werkzeug
```

---

### 4. Configure PostgreSQL Database

```bash
psql -U postgres -c "CREATE DATABASE smart_travel;"
psql -U postgres -d smart_travel -f db/schema.sql
```

---

### 5. Configure Environment Variables

```bash
cp .env.example .env
```

Update `.env` with your PostgreSQL credentials.

---

### 6. Run the Application

```bash
python app.py
```

Open in browser:

```bash
http://localhost:5000
```

---

## Core Database Modules

| Table | Purpose |
|---|---|
| users | User accounts |
| trips | Trip information |
| expenses | Expense records |
| expense_splits | Auto-generated expense shares |
| settlements | Settlement tracking |
| bookings | Travel bookings |
| activities | Trip itinerary |

---

## Demo

```md
[Watch Demo](./demo/TripBuddy_demo.mp4)
```

---

## Future Enhancements

- AI-based travel recommendations
- Real-time group chat
- Google Maps integration
- Expense analytics dashboard
- Mobile application support

---

## Contributing

Contributions are welcome through pull requests and issue reporting.

---

## Contact

For suggestions or collaboration opportunities, feel free to open an issue on GitHub.
