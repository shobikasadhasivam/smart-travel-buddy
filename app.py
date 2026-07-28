from flask import Flask, render_template, request, redirect, session, flash, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from psycopg2.extras import DictCursor
from utils.helpers import get_db_connection
from config import Config
from datetime import datetime

app = Flask(__name__)
app.config.from_object(Config)

# Helper function to get current date
def get_current_date():
    return datetime.now().date()

# Make datetime available in all templates
@app.context_processor
def utility_processor():
    return {'datetime': datetime, 'now': datetime.now()}

# ---------------- HOME ----------------
@app.route("/")
def home():
    return render_template("home.html")

# ---------------- AUTH ----------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name")
        email = request.form.get("email")
        password = request.form.get("password")

        if not name or not email or not password:
            flash("All fields are required", "danger")
            return redirect(url_for("register"))

        password_hash = generate_password_hash(password)

        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=DictCursor)

        cur.execute("SELECT 1 FROM users WHERE email=%s", (email,))
        if cur.fetchone():
            flash("Email already exists", "danger")
            cur.close()
            conn.close()
            return redirect(url_for("register"))

        cur.execute(
            "INSERT INTO users (name, email, password) VALUES (%s,%s,%s)",
            (name, email, password_hash)
        )
        conn.commit()
        cur.close()
        conn.close()

        flash("Registration successful. Please login.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")

        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=DictCursor)

        cur.execute("SELECT * FROM users WHERE email=%s", (email,))
        user = cur.fetchone()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["user_id"]
            session["user_name"] = user["name"]
            cur.close()
            conn.close()
            return redirect(url_for("dashboard"))

        flash("Invalid email or password", "danger")
        cur.close()
        conn.close()
        return redirect(url_for("login"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ---------------- DASHBOARD ----------------
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=DictCursor)

    # Get user's trips
    cur.execute("""
        SELECT t.trip_id, t.name, t.destination, t.start_date, t.end_date, t.budget
        FROM trips t
        JOIN group_members gm ON t.trip_id = gm.trip_id
        WHERE gm.user_id = %s
        ORDER BY t.start_date ASC
    """, (session["user_id"],))
    trips = cur.fetchall()

    # Get upcoming trips (limited to 3)
    upcoming_trips = trips[:3] if trips else []

    # Get recent bookings
    cur.execute("""
        SELECT b.booking_id, b.booking_type, b.details, b.date, b.cost, t.name as trip_name
        FROM bookings b
        JOIN trips t ON b.trip_id = t.trip_id
        JOIN group_members gm ON t.trip_id = gm.trip_id
        WHERE gm.user_id = %s
        ORDER BY b.date DESC
        LIMIT 5
    """, (session["user_id"],))
    bookings = cur.fetchall()

    cur.close()
    conn.close()

    return render_template("dashboard.html", trips=trips, upcoming_trips=upcoming_trips, bookings=bookings)

# ---------------- MY TRIPS ----------------
@app.route("/trips")
def trips():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=DictCursor)

    cur.execute("""
        SELECT
            t.trip_id,
            t.name,
            t.destination,
            t.start_date,
            t.end_date,
            t.budget
        FROM trips t
        JOIN group_members gm ON t.trip_id = gm.trip_id
        WHERE gm.user_id = %s
        ORDER BY t.start_date DESC
    """, (session["user_id"],))

    trips = cur.fetchall()
    cur.close()
    conn.close()

    return render_template("trip.html", trips=trips)

# ---------------- TRIP DETAILS ----------------
# ---------------- TRIP DETAILS ----------------
@app.route("/trip/<int:trip_id>")
def trip_details(trip_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=DictCursor)

    # Check if user is part of this trip
    cur.execute("""
        SELECT 1 FROM group_members WHERE trip_id = %s AND user_id = %s
    """, (trip_id, session["user_id"]))
    if not cur.fetchone():
        cur.close()
        conn.close()
        flash("You don't have access to this trip", "danger")
        return redirect(url_for("trips"))

    # Get trip details
    cur.execute("""
        SELECT t.*, 
               COALESCE((SELECT SUM(amount) FROM expenses WHERE trip_id = t.trip_id), 0) as total_expenses
        FROM trips t
        WHERE t.trip_id = %s
    """, (trip_id,))
    trip = cur.fetchone()

    # Get expenses
    cur.execute("""
        SELECT e.expense_id, e.amount, e.description, e.date, u.name as paid_by_name
        FROM expenses e
        LEFT JOIN users u ON e.paid_by = u.user_id
        WHERE e.trip_id = %s
        ORDER BY e.date DESC
    """, (trip_id,))
    expenses = cur.fetchall()

    # Get group members
    cur.execute("""
        SELECT u.user_id, u.name, u.email
        FROM users u
        JOIN group_members gm ON u.user_id = gm.user_id
        WHERE gm.trip_id = %s
    """, (trip_id,))
    members = cur.fetchall()

    # Get activities - with error handling if table doesn't exist yet
    activities = []
    try:
        cur.execute("""
            SELECT activity_id, title, description, date, time, cost
            FROM activities
            WHERE trip_id = %s
            ORDER BY date ASC NULLS LAST, time ASC
        """, (trip_id,))
        activities = cur.fetchall()
    except Exception as e:
        print(f"Activities table not found: {e}")
        # Table doesn't exist yet, that's fine

    # Calculate settlements
    settlements = []
    if members and expenses:
        member_count = len(members)
        total_expense = sum(float(e['amount']) for e in expenses)
        per_person = total_expense / member_count if member_count > 0 else 0
        
        # Calculate balances
        balances = {}
        for member in members:
            paid = sum(float(e['amount']) for e in expenses if e['paid_by_name'] == member['name'])
            balances[member['name']] = paid - per_person
        
        # Generate settlement suggestions
        debtors = [(name, -bal) for name, bal in balances.items() if bal < 0]
        creditors = [(name, bal) for name, bal in balances.items() if bal > 0]
        
        debtors.sort(key=lambda x: -x[1])
        creditors.sort(key=lambda x: -x[1])
        
        i, j = 0, 0
        while i < len(debtors) and j < len(creditors):
            debtor_name, debt_amount = debtors[i]
            creditor_name, credit_amount = creditors[j]
            settlement = min(debt_amount, credit_amount)
            if settlement > 0.01:
                settlements.append({
                    'type': 'pay',
                    'from': debtor_name,
                    'to': creditor_name,
                    'amount': round(settlement, 2)
                })
            debtors[i] = (debtor_name, debt_amount - settlement)
            creditors[j] = (creditor_name, credit_amount - settlement)
            if debt_amount - settlement < 0.01:
                i += 1
            if credit_amount - settlement < 0.01:
                j += 1

    cur.close()
    conn.close()

    return render_template("itinerary.html", trip=trip, expenses=expenses, members=members, settlements=settlements, activities=activities)

# ---------------- CREATE TRIPS ----------------
@app.route("/create-trip", methods=["GET", "POST"])
def create_trip():
    if "user_id" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        name = request.form.get("name")
        destination = request.form.get("destination")
        start_date = request.form.get("start_date")
        end_date = request.form.get("end_date")
        budget = request.form.get("budget")
        description = request.form.get("description")
        is_group = request.form.get("is_group") == "on"
        members_emails = request.form.getlist("members")

        # Debug print
        print("Form data received:")
        print(f"name: {name}")
        print(f"destination: {destination}")
        print(f"start_date: {start_date}")
        print(f"end_date: {end_date}")
        print(f"budget: {budget}")
        print(f"description: {description}")

        # Validate required fields
        if not name or not destination:
            flash("Trip name and destination are required", "danger")
            return redirect(url_for("create_trip"))
        
        if not start_date or not end_date:
            flash("Start date and end date are required", "danger")
            return redirect(url_for("create_trip"))

        # Convert empty strings to None or provide default values
        budget = float(budget) if budget and budget.strip() else None
        
        # IMPORTANT: description is NOT NULL in database, so provide a default if empty
        if not description or description.strip() == "":
            description = "No description provided"

        conn = None
        cur = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()

            # Insert the trip
            cur.execute("""
                INSERT INTO trips 
                (user_id, name, destination, start_date, end_date, budget, description)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING trip_id
            """, (
                session["user_id"],
                name,
                destination,
                start_date,
                end_date,
                budget,
                description
            ))

            result = cur.fetchone()
            trip_id = result['trip_id'] if result else None
            
            if not trip_id:
                raise Exception("Failed to get trip_id")
                
            print(f"✅ Trip created with ID: {trip_id}")

            # Add current user as member
            cur.execute("""
                INSERT INTO group_members (trip_id, user_id)
                VALUES (%s, %s)
                ON CONFLICT (trip_id, user_id) DO NOTHING
            """, (trip_id, session["user_id"]))

            # Add other members if provided
            if members_emails:
                for email in members_emails:
                    if email and email.strip():
                        email = email.strip()
                        print(f"Adding member: {email}")
                        
                        # Check if user exists
                        cur.execute("SELECT user_id FROM users WHERE email = %s", (email,))
                        user = cur.fetchone()
                        
                        if user:
                            user_id_val = user['user_id'] if user else None
                            cur.execute("""
                                INSERT INTO group_members (trip_id, user_id)
                                VALUES (%s, %s)
                                ON CONFLICT (trip_id, user_id) DO NOTHING
                            """, (trip_id, user_id_val))
                        else:
                            # Add invitation for non-existing user
                            cur.execute("""
                                INSERT INTO trip_invitations (trip_id, invited_email, status)
                                VALUES (%s, %s, 'pending')
                            """, (trip_id, email))

            conn.commit()
            flash("Trip created successfully!", "success")
            return redirect(url_for("trips"))

        except Exception as e:
            print(f"❌ Error creating trip: {e}")
            import traceback
            traceback.print_exc()
            if conn:
                conn.rollback()
            flash(f"Error creating trip: {str(e)}", "danger")
            return redirect(url_for("create_trip"))
        
        finally:
            if cur:
                cur.close()
            if conn:
                conn.close()

    return render_template("create-trip.html")

# ---------------- ACTIVITIES (ITINERARY) ----------------
# ---------------- ACTIVITIES (ITINERARY) ----------------
@app.route("/trip/<int:trip_id>/add_activity", methods=["POST"])
def add_activity(trip_id):
    if "user_id" not in session:
        return redirect(url_for("login"))
    
    title = request.form.get("title")
    date = request.form.get("date")
    time = request.form.get("time")
    description = request.form.get("description")
    cost = request.form.get("cost")
    
    if not title:
        flash("Activity title is required", "danger")
        return redirect(url_for("trip_details", trip_id=trip_id))
    
    conn = get_db_connection()
    cur = conn.cursor()
    
    try:
        # Create activities table if not exists
        cur.execute("""
            CREATE TABLE IF NOT EXISTS activities (
                activity_id SERIAL PRIMARY KEY,
                trip_id INTEGER REFERENCES trips(trip_id) ON DELETE CASCADE,
                title VARCHAR(200) NOT NULL,
                description TEXT,
                date DATE,
                time TIME,
                cost NUMERIC(10,2),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
        
        # Insert activity
        cur.execute("""
            INSERT INTO activities (trip_id, title, description, date, time, cost)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (trip_id, title, description, date, time, float(cost) if cost else None))
        
        conn.commit()
        flash("Activity added successfully!", "success")
        
    except Exception as e:
        print(f"Error adding activity: {e}")
        conn.rollback()
        flash(f"Error adding activity: {str(e)}", "danger")
    
    finally:
        cur.close()
        conn.close()
    
    return redirect(url_for("trip_details", trip_id=trip_id))

# ---------------- ADD EXPENSE TO TRIP ----------------
# ---------------- ADD EXPENSE TO TRIP ----------------
@app.route("/trip/<int:trip_id>/add_expense", methods=["GET", "POST"])
def add_expense(trip_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=DictCursor)

    # Check if user is part of this trip
    cur.execute("""
        SELECT 1 FROM group_members WHERE trip_id = %s AND user_id = %s
    """, (trip_id, session["user_id"]))
    if not cur.fetchone():
        cur.close()
        conn.close()
        flash("You don't have access to this trip", "danger")
        return redirect(url_for("trips"))

    if request.method == "POST":
        amount = request.form.get("amount")
        description = request.form.get("description")
        paid_by = request.form.get("paid_by")
        date = request.form.get("date")
        
        from datetime import datetime

        if not amount or not description:
            flash("Amount and description are required.", "danger")
            return redirect(url_for("add_expense", trip_id=trip_id))

        # If no paid_by specified, use current user
        if not paid_by:
            paid_by = session["user_id"]
        
        # If no date specified, use today
        if not date:
            date = datetime.now().date()

        cur.execute("""
            INSERT INTO expenses (trip_id, amount, description, paid_by, date)
            VALUES (%s, %s, %s, %s, %s)
        """, (trip_id, amount, description, paid_by, date))
        
        conn.commit()
        flash("Expense added successfully!", "success")
        cur.close()
        conn.close()
        return redirect(url_for("trip_details", trip_id=trip_id))

    # GET request - show the form
    # Get trip members for dropdown
    cur.execute("""
        SELECT u.user_id, u.name
        FROM users u
        JOIN group_members gm ON u.user_id = gm.user_id
        WHERE gm.trip_id = %s
    """, (trip_id,))
    members = cur.fetchall()

    cur.close()
    conn.close()
    
    return render_template("add_expense.html", trip_id=trip_id, members=members)
# ---------------- EXPENSES PAGE ----------------
# ---------------- EXPENSES PAGE ----------------
@app.route("/expenses")
def expenses():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=DictCursor)

    # Get all user's trips with expense totals
    cur.execute("""
        SELECT t.trip_id, t.name, t.destination, 
               COALESCE(t.budget, 0) as budget,
               COALESCE((SELECT SUM(amount) FROM expenses WHERE trip_id = t.trip_id), 0) as total_expenses
        FROM trips t
        JOIN group_members gm ON t.trip_id = gm.trip_id
        WHERE gm.user_id = %s
    """, (session["user_id"],))
    trips = cur.fetchall()

    # Calculate totals
    total_spent = sum(float(t['total_expenses']) for t in trips)
    total_budget = sum(float(t['budget']) for t in trips)
    total_remaining = total_budget - total_spent if total_budget > 0 else 0
    
    # Get recent expenses
    cur.execute("""
        SELECT e.amount, e.description, e.date, t.name as trip_name, u.name as paid_by,
               (SELECT COUNT(*) FROM group_members WHERE trip_id = t.trip_id) as split_count
        FROM expenses e
        JOIN trips t ON e.trip_id = t.trip_id
        JOIN group_members gm ON t.trip_id = gm.trip_id
        JOIN users u ON e.paid_by = u.user_id
        WHERE gm.user_id = %s
        ORDER BY e.date DESC
        LIMIT 10
    """, (session["user_id"],))
    recent_expenses = cur.fetchall()

    cur.close()
    conn.close()

    return render_template("expenses.html", trips=trips, expenses=recent_expenses, 
                          total_spent=total_spent, total_remaining=total_remaining)

# ---------------- GROUP PAGE ----------------
# ---------------- GROUP PAGE ----------------
@app.route("/group", methods=["GET", "POST"])
def group():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=DictCursor)

    if request.method == "POST":
        trip_name = request.form.get("trip_name")
        destination = request.form.get("destination")
        description = request.form.get("description")
        start_date = request.form.get("start_date")
        end_date = request.form.get("end_date")
        members_emails = request.form.getlist("members")

        if not trip_name or not destination:
            flash("Trip name and destination are required", "danger")
            return redirect(url_for("group"))

        cur.execute("""
            INSERT INTO trips (user_id, name, destination, description, start_date, end_date)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING trip_id
        """, (session["user_id"], trip_name, destination, description, start_date, end_date))

        trip_id = cur.fetchone()[0]

        # Add current user as member
        cur.execute("""
            INSERT INTO group_members (trip_id, user_id)
            VALUES (%s, %s)
            ON CONFLICT (trip_id, user_id) DO NOTHING
        """, (trip_id, session["user_id"]))

        # Add other members
        if members_emails:
            for email in members_emails:
                if email and email.strip():
                    cur.execute("SELECT user_id FROM users WHERE email = %s", (email.strip(),))
                    user = cur.fetchone()
                    if user:
                        user_id_val = user['user_id'] if isinstance(user, dict) else user[0]
                        cur.execute("""
                            INSERT INTO group_members (trip_id, user_id)
                            VALUES (%s, %s)
                            ON CONFLICT (trip_id, user_id) DO NOTHING
                        """, (trip_id, user_id_val))
                    else:
                        cur.execute("""
                            INSERT INTO trip_invitations (trip_id, invited_email, status)
                            VALUES (%s, %s, 'pending')
                        """, (trip_id, email.strip()))

        conn.commit()
        cur.close()
        conn.close()

        flash("Group created successfully", "success")
        return redirect(url_for("trips"))

    # GET request - show user's groups
    cur.execute("""
        SELECT t.trip_id, t.name, t.destination, t.description,
               (SELECT COUNT(*) FROM group_members WHERE trip_id = t.trip_id) as member_count
        FROM trips t
        JOIN group_members gm ON t.trip_id = gm.trip_id
        WHERE gm.user_id = %s
        ORDER BY t.created_at DESC
    """, (session["user_id"],))
    groups = cur.fetchall()
    
    # Get members for each group
    groups_with_members = []
    for group_row in groups:
        # Get the actual values - handle both dict and tuple results
        if isinstance(group_row, dict):
            trip_id = group_row['trip_id']
            trip_name = group_row['name']
            trip_destination = group_row['destination']
            trip_description = group_row['description']
            member_count = group_row['member_count']
        else:
            trip_id = group_row[0]
            trip_name = group_row[1]
            trip_destination = group_row[2]
            trip_description = group_row[3]
            member_count = group_row[4]
        
        cur.execute("""
            SELECT u.name, LEFT(u.name, 1) as initials
            FROM users u
            JOIN group_members gm ON u.user_id = gm.user_id
            WHERE gm.trip_id = %s
            LIMIT 6
        """, (trip_id,))
        members = cur.fetchall()
        
        members_list = []
        for member in members:
            if isinstance(member, dict):
                members_list.append({
                    'name': member['name'],
                    'initials': member['initials'] or member['name'][0] if member['name'] else '?'
                })
            else:
                members_list.append({
                    'name': member[0],
                    'initials': member[1] or member[0][0] if member[0] else '?'
                })
        
        groups_with_members.append({
            'id': trip_id,
            'name': trip_name,
            'destination': trip_destination,
            'description': trip_description,
            'member_count': member_count,
            'members': members_list
        })

    cur.close()
    conn.close()

    return render_template("group.html", groups=groups_with_members)

# ---------------- BOOKINGS ----------------
@app.route("/booking", methods=["GET", "POST"])
@app.route("/bookings", methods=["GET", "POST"])
def booking():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=DictCursor)

    # Add booking
    if request.method == "POST":
        trip_id = request.form.get("trip_id")
        booking_type = request.form.get("type")
        details = request.form.get("name")
        date = request.form.get("date")
        cost = request.form.get("cost")

        if trip_id and booking_type and details:
            cur.execute("""
                INSERT INTO bookings
                (trip_id, user_id, booking_type, details, date, cost)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                trip_id,
                session["user_id"],
                booking_type,
                details,
                date if date else None,
                cost if cost else None
            ))

            conn.commit()
            flash("Booking added!", "success")
        else:
            flash("Please fill all required fields", "danger")

    # User trips for dropdown
    cur.execute("""
        SELECT t.trip_id, t.name
        FROM trips t
        JOIN group_members gm ON t.trip_id = gm.trip_id
        WHERE gm.user_id = %s
        ORDER BY t.start_date DESC
    """, (session["user_id"],))

    trips = cur.fetchall()

    # Show bookings
    cur.execute("""
        SELECT
            b.booking_id,
            b.trip_id,
            b.booking_type as type,
            b.details as name,
            b.date,
            b.cost,
            t.name as trip_name
        FROM bookings b
        JOIN trips t ON b.trip_id = t.trip_id
        WHERE b.user_id = %s
        ORDER BY b.date DESC
    """, (session["user_id"],))

    bookings = cur.fetchall()

    cur.close()
    conn.close()

    return render_template("booking.html", trips=trips, bookings=bookings)

# ---------------- LOST & FOUND ----------------
@app.route("/lost", methods=["GET", "POST"])
@app.route("/lostfound", methods=["GET", "POST"])
def lost_items():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=DictCursor)

    if request.method == "POST":
        trip_id = request.form.get("trip_id")
        description = request.form.get("description")
        location = request.form.get("location")
        date_lost = request.form.get("date_lost")
        additional_info = request.form.get("additional_info")

        if trip_id and description:
            cur.execute("""
                INSERT INTO lost_items (trip_id, user_id, description, location, date_lost, additional_info)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (trip_id, session["user_id"], description, location, date_lost, additional_info))
            conn.commit()
            flash("Item reported successfully!", "success")
        else:
            flash("Please provide trip and description", "danger")

    # Get user's trips for dropdown
    cur.execute("""
        SELECT t.trip_id, t.name
        FROM trips t
        JOIN group_members gm ON t.trip_id = gm.trip_id
        WHERE gm.user_id = %s
    """, (session["user_id"],))
    user_trips = cur.fetchall()

    # Get lost items
    cur.execute("""
        SELECT l.item_id, l.description, l.status, l.location, l.date_lost, l.additional_info, t.name AS trip_name
        FROM lost_items l
        JOIN trips t ON l.trip_id = t.trip_id
        WHERE l.user_id = %s
        ORDER BY l.reported_at DESC
    """, (session["user_id"],))

    items = cur.fetchall()

    cur.close()
    conn.close()

    return render_template("lost.html", items=items, trips=user_trips)

# ---------------- REVIEWS ----------------
@app.route("/reviews", methods=["GET", "POST"])
def reviews():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=DictCursor)

    if request.method == "POST":
        trip_id = request.form.get("trip_id")
        rating = request.form.get("rating")
        comment = request.form.get("comment")
        
        if trip_id and rating and comment:
            cur.execute("""
                INSERT INTO reviews (trip_id, user_id, rating, comment)
                VALUES (%s, %s, %s, %s)
            """, (trip_id, session["user_id"], rating, comment))
            conn.commit()
            flash("Review submitted!", "success")
        else:
            flash("Please fill all fields", "danger")

    # Show completed trips for review selection
    cur.execute("""
        SELECT t.trip_id, t.name, t.destination
        FROM trips t
        JOIN group_members gm ON t.trip_id = gm.trip_id
        WHERE gm.user_id = %s 
        AND t.end_date < CURRENT_DATE
        AND t.trip_id NOT IN (
            SELECT trip_id FROM reviews WHERE user_id = %s
        )
    """, (session["user_id"], session["user_id"]))
    reviewable_trips = cur.fetchall()

    # Show user's own reviews
    cur.execute("""
        SELECT r.rating, r.comment, r.reviewed_at, t.name as trip_name, t.destination
        FROM reviews r
        JOIN trips t ON r.trip_id = t.trip_id
        WHERE r.user_id = %s
        ORDER BY r.reviewed_at DESC
    """, (session["user_id"],))
    user_reviews = cur.fetchall()

    cur.close()
    conn.close()
    
    return render_template("reviews.html", reviewable_trips=reviewable_trips, user_reviews=user_reviews)

# ---------------- ADMIN ----------------
@app.route("/admin")
def admin():
    if session.get("user_id") != 1:
        flash("Admin access required", "danger")
        return redirect(url_for("home"))
    
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=DictCursor)

    # Get stats
    cur.execute("SELECT COUNT(*) as count FROM users")
    users_count = cur.fetchone()['count']
    
    cur.execute("SELECT COUNT(*) as count FROM trips")
    trips_count = cur.fetchone()['count']
    
    cur.execute("SELECT COUNT(*) as count FROM bookings")
    bookings_count = cur.fetchone()['count']
    
    cur.execute("SELECT COALESCE(SUM(cost), 0) as revenue FROM bookings")
    revenue = cur.fetchone()['revenue']

    # Recent users
    cur.execute("""
        SELECT user_id, name, email, created_at as join_date,
               (SELECT COUNT(*) FROM group_members WHERE user_id = users.user_id) as trip_count
        FROM users
        ORDER BY created_at DESC
        LIMIT 5
    """)
    recent_users = cur.fetchall()

    # Recent trips
    cur.execute("""
        SELECT t.trip_id, t.name, t.destination, t.start_date, t.end_date, t.budget, u.name as user_name
        FROM trips t
        JOIN users u ON t.user_id = u.user_id
        ORDER BY t.created_at DESC
        LIMIT 5
    """)
    recent_trips = cur.fetchall()

    # Recent bookings
    cur.execute("""
        SELECT b.booking_id, b.booking_type as type, b.details, b.date, b.cost, t.name as trip_name
        FROM bookings b
        JOIN trips t ON b.trip_id = t.trip_id
        ORDER BY b.date DESC
        LIMIT 5
    """)
    recent_bookings = cur.fetchall()

    cur.close()
    conn.close()

    return render_template("admin.html", 
                          users_count=users_count,
                          trips_count=trips_count,
                          bookings_count=bookings_count,
                          revenue=revenue,
                          recent_users=recent_users,
                          recent_trips=recent_trips,
                          recent_bookings=recent_bookings)

# ---------------- ITINERARY (alias for trip_details) ----------------
@app.route("/itinerary")
def itinerary_redirect():
    if "user_id" not in session:
        return redirect(url_for("login"))
    # Just redirect to trips page if no specific trip selected
    return redirect(url_for("trips"))

if __name__ == "__main__":
    app.run(debug=True)