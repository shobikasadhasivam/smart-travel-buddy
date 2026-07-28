-- Drop all tables in reverse dependency order
DROP TABLE IF EXISTS trip_invitations, reviews, lost_items, bookings, expenses, group_members, trips, users CASCADE;

-- USERS
CREATE TABLE users (
    user_id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    password TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- TRIPS
CREATE TABLE trips (
    trip_id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(user_id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,
    description TEXT,
    destination VARCHAR(100) NOT NULL,
    start_date DATE,
    end_date DATE,
    budget NUMERIC(10, 2) CHECK (budget >= 0),
    total_expenses NUMERIC(10,2) DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- GROUP MEMBERS
CREATE TABLE group_members (
    id SERIAL PRIMARY KEY,
    trip_id INTEGER REFERENCES trips(trip_id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(user_id) ON DELETE CASCADE,
    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (trip_id, user_id)
);

-- EXPENSES
CREATE TABLE expenses (
    expense_id SERIAL PRIMARY KEY,
    trip_id INTEGER REFERENCES trips(trip_id) ON DELETE CASCADE,
    paid_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    description TEXT,
    amount NUMERIC(10, 2) CHECK (amount >= 0),
    date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- BOOKINGS (FIXED - using correct column names)
CREATE TABLE bookings (
    booking_id SERIAL PRIMARY KEY,
    trip_id INTEGER REFERENCES trips(trip_id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(user_id) ON DELETE CASCADE,
    booking_type VARCHAR(50) CHECK (booking_type IN ('Hotel', 'Flight', 'Activity', 'Train', 'Cab')),
    details VARCHAR(200),
    date DATE,
    cost NUMERIC(10, 2) CHECK (cost >= 0),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- LOST ITEMS (FIXED - adding missing columns)
CREATE TABLE lost_items (
    item_id SERIAL PRIMARY KEY,
    trip_id INTEGER REFERENCES trips(trip_id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    description TEXT NOT NULL,
    location VARCHAR(200),
    date_lost DATE,
    additional_info TEXT,
    status VARCHAR(20) CHECK (status IN ('lost', 'found')) DEFAULT 'lost',
    reported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- REVIEWS
CREATE TABLE reviews (
    review_id SERIAL PRIMARY KEY,
    trip_id INTEGER REFERENCES trips(trip_id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    rating INTEGER CHECK (rating BETWEEN 1 AND 5),
    comment TEXT,
    reviewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- TRIP INVITATIONS
CREATE TABLE trip_invitations (
    invitation_id SERIAL PRIMARY KEY,
    trip_id INTEGER REFERENCES trips(trip_id) ON DELETE CASCADE,
    invited_email VARCHAR(100) NOT NULL,
    status VARCHAR(20) CHECK (status IN ('pending', 'accepted', 'declined')) DEFAULT 'pending',
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- INDEXES
CREATE INDEX idx_trip_user ON trips(user_id);
CREATE INDEX idx_group_members_trip_user ON group_members(trip_id, user_id);
CREATE INDEX idx_expenses_trip ON expenses(trip_id);
CREATE INDEX idx_bookings_trip ON bookings(trip_id);
CREATE INDEX idx_lost_items_trip ON lost_items(trip_id);
CREATE INDEX idx_reviews_trip ON reviews(trip_id);

--------------------------------------------------------
-- PROCEDURE: Auto-calculate total expenses for trip
--------------------------------------------------------
CREATE OR REPLACE FUNCTION update_trip_expense_total()
RETURNS TRIGGER AS $$
BEGIN
    UPDATE trips
    SET total_expenses = (
        SELECT COALESCE(SUM(amount), 0)
        FROM expenses
        WHERE trip_id = COALESCE(NEW.trip_id, OLD.trip_id)
    )
    WHERE trip_id = COALESCE(NEW.trip_id, OLD.trip_id);
    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

-- TRIGGER on expenses for recalculating total
DROP TRIGGER IF EXISTS trg_update_trip_expenses ON expenses;
CREATE TRIGGER trg_update_trip_expenses
AFTER INSERT OR UPDATE OR DELETE ON expenses
FOR EACH ROW
EXECUTE FUNCTION update_trip_expense_total();

--------------------------------------------------------
-- PROCEDURE: Auto-split expense (demonstration)
--------------------------------------------------------
CREATE OR REPLACE FUNCTION auto_split_expense()
RETURNS TRIGGER AS $$
DECLARE
    member_count INTEGER;
    amount_per_person NUMERIC(10,2);
BEGIN
    SELECT COUNT(*) INTO member_count
    FROM group_members
    WHERE trip_id = NEW.trip_id;

    IF member_count > 0 THEN
        amount_per_person := NEW.amount / member_count;
        RAISE NOTICE 'Expense %.2f split among % members: %.2f each.',
            NEW.amount, member_count, amount_per_person;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- TRIGGER for expense splitting
DROP TRIGGER IF EXISTS trg_auto_split_expense ON expenses;
CREATE TRIGGER trg_auto_split_expense
AFTER INSERT ON expenses
FOR EACH ROW
EXECUTE FUNCTION auto_split_expense();