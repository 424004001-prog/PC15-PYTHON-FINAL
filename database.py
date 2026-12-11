import mysql.connector
from mysql.connector import Error


# ==========================================
# DATABASE CONFIGURATION
# ==========================================

DB_HOST = "localhost"
DB_USER = "root"
DB_PASSWORD = ""
DB_NAME = "eventease_objectives_db"


# ==========================================
# DATABASE CONNECTION
# ==========================================

def get_connection():
    return mysql.connector.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME
    )


# ==========================================
# INITIALIZE DATABASE AND TABLES
# ==========================================

def initialize_database():
    connection = mysql.connector.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASSWORD
    )

    cursor = connection.cursor()
    cursor.execute(f"CREATE DATABASE IF NOT EXISTS {DB_NAME}")
    cursor.close()
    connection.close()

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INT AUTO_INCREMENT PRIMARY KEY,
            event_name VARCHAR(150) NOT NULL,
            description TEXT NOT NULL,
            event_date DATE NOT NULL,
            start_time TIME NOT NULL,
            end_time TIME NOT NULL,
            venue VARCHAR(150) NOT NULL,
            max_participants INT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INT AUTO_INCREMENT PRIMARY KEY,
            student_id VARCHAR(50) UNIQUE NOT NULL,
            full_name VARCHAR(150) NOT NULL,
            course VARCHAR(100) NOT NULL,
            year_level VARCHAR(30) NOT NULL,
            contact VARCHAR(50) NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS registrations (
            id INT AUTO_INCREMENT PRIMARY KEY,
            student_id INT NOT NULL,
            event_id INT NOT NULL,
            registration_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            UNIQUE KEY unique_registration (
                student_id, event_id
            ),

            FOREIGN KEY (student_id)
                REFERENCES students(id),

            FOREIGN KEY (event_id)
                REFERENCES events(id)
        )
    """)

    connection.commit()
    cursor.close()
    connection.close()

    print("EventEase database initialized successfully!")


# ==========================================
# ADD EVENT
# ==========================================

def add_event(name, description, event_date,
              start_time, end_time, venue, max_participants):

    if not name.strip():
        raise ValueError("Event name is required.")

    if not description.strip():
        raise ValueError("Event description is required.")

    if not venue.strip():
        raise ValueError("Event venue is required.")

    if start_time >= end_time:
        raise ValueError("End time must be later than start time.")

    if int(max_participants) <= 0:
        raise ValueError("Maximum participants must be positive.")

    connection = get_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("""
            INSERT INTO events (
                event_name,
                description,
                event_date,
                start_time,
                end_time,
                venue,
                max_participants
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (
            name.strip(),
            description.strip(),
            event_date,
            start_time,
            end_time,
            venue.strip(),
            int(max_participants)
        ))

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        cursor.close()
        connection.close()


# ==========================================
# UPDATE EVENT
# ==========================================

def update_event(event_id, name, description, event_date,
                 start_time, end_time, venue, max_participants):

    if not name.strip():
        raise ValueError("Event name is required.")

    if not description.strip():
        raise ValueError("Event description is required.")

    if not venue.strip():
        raise ValueError("Event venue is required.")

    if start_time >= end_time:
        raise ValueError("End time must be later than start time.")

    if int(max_participants) <= 0:
        raise ValueError("Maximum participants must be positive.")

    connection = get_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("""
            SELECT COUNT(*) FROM registrations WHERE event_id = %s
        """, (event_id,))
        current_registered = cursor.fetchone()[0]

        if int(max_participants) < current_registered:
            raise ValueError(
                f"Maximum participants cannot be less than currently registered students ({current_registered})."
            )

        cursor.execute("""
            UPDATE events
            SET event_name = %s,
                description = %s,
                event_date = %s,
                start_time = %s,
                end_time = %s,
                venue = %s,
                max_participants = %s
            WHERE id = %s
        """, (
            name.strip(),
            description.strip(),
            event_date,
            start_time,
            end_time,
            venue.strip(),
            int(max_participants),
            event_id
        ))

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        cursor.close()
        connection.close()


# ==========================================
# GET EVENTS AND AVAILABLE SLOTS
# ==========================================

def get_events():
    connection = get_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("""
            SELECT
                e.id,
                e.event_name,
                e.description,
                e.event_date,
                e.start_time,
                e.end_time,
                e.venue,
                e.max_participants,
                COUNT(r.id) AS registered,
                GREATEST(
                    e.max_participants - COUNT(r.id), 0
                ) AS remaining

            FROM events e

            LEFT JOIN registrations r
                ON e.id = r.event_id

            GROUP BY e.id

            ORDER BY e.event_date, e.start_time
        """)

        return cursor.fetchall()

    finally:
        cursor.close()
        connection.close()


# ==========================================
# DELETE EVENT
# ==========================================

def delete_event(event_id):
    connection = get_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("""
            DELETE FROM registrations
            WHERE event_id = %s
        """, (event_id,))

        cursor.execute("""
            DELETE FROM events
            WHERE id = %s
        """, (event_id,))

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        cursor.close()
        connection.close()


# ==========================================
# REGISTER STUDENT
# ==========================================

def register_student(student_id, full_name, course,
                     year_level, contact, event_id):

    connection = get_connection()
    cursor = connection.cursor()

    try:
        connection.start_transaction()

        # LOCK SELECTED EVENT
        cursor.execute("""
            SELECT
                event_date,
                start_time,
                end_time,
                max_participants
            FROM events
            WHERE id = %s
            FOR UPDATE
        """, (event_id,))

        event = cursor.fetchone()

        if not event:
            raise ValueError("Selected event does not exist.")

        event_date, start_time, end_time, maximum = event

        if start_time >= end_time:
            raise ValueError("Invalid event schedule.")

        # FIND EXISTING STUDENT
        cursor.execute("""
            SELECT id
            FROM students
            WHERE student_id = %s
        """, (student_id,))

        student = cursor.fetchone()

        if student:
            internal_student_id = student[0]

            cursor.execute("""
                UPDATE students
                SET full_name = %s,
                    course = %s,
                    year_level = %s,
                    contact = %s
                WHERE id = %s
            """, (
                full_name,
                course,
                year_level,
                contact,
                internal_student_id
            ))

        else:
            cursor.execute("""
                INSERT INTO students (
                    student_id,
                    full_name,
                    course,
                    year_level,
                    contact
                )
                VALUES (%s, %s, %s, %s, %s)
            """, (
                student_id,
                full_name,
                course,
                year_level,
                contact
            ))

            internal_student_id = cursor.lastrowid

        # CHECK DUPLICATE REGISTRATION
        cursor.execute("""
            SELECT id
            FROM registrations
            WHERE student_id = %s
            AND event_id = %s
        """, (internal_student_id, event_id))

        if cursor.fetchone():
            raise ValueError(
                "You are already registered for this event."
            )

        # CHECK SCHEDULE CONFLICT
        cursor.execute("""
            SELECT e.event_name
            FROM registrations r

            JOIN events e
                ON r.event_id = e.id

            WHERE r.student_id = %s
            AND e.event_date = %s
            AND e.start_time < %s
            AND e.end_time > %s
        """, (
            internal_student_id,
            event_date,
            end_time,
            start_time
        ))

        conflict = cursor.fetchone()

        if conflict:
            raise ValueError(
                "Schedule conflict! You are already registered "
                "for " + conflict[0] + "."
            )

        # CHECK AVAILABLE SLOTS
        cursor.execute("""
            SELECT COUNT(*)
            FROM registrations
            WHERE event_id = %s
        """, (event_id,))

        registered = cursor.fetchone()[0]

        if registered >= maximum:
            raise ValueError("This event is already full.")

        # SAVE REGISTRATION
        cursor.execute("""
            INSERT INTO registrations (
                student_id,
                event_id
            )
            VALUES (%s, %s)
        """, (internal_student_id, event_id))

        connection.commit()

        return True

    except Exception:
        connection.rollback()
        raise

    finally:
        cursor.close()
        connection.close()


# ==========================================
# GET ALL REGISTRATIONS
# ==========================================

def get_registrations():
    connection = get_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("""
            SELECT
                r.id,
                s.student_id,
                s.full_name,
                s.course,
                s.year_level,
                s.contact,
                e.event_name,
                e.event_date,
                e.start_time,
                e.venue,
                r.registration_date

            FROM registrations r

            JOIN students s
                ON r.student_id = s.id

            JOIN events e
                ON r.event_id = e.id

            ORDER BY r.registration_date DESC
        """)

        return cursor.fetchall()

    finally:
        cursor.close()
        connection.close()