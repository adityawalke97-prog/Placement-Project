
import os
import re
import sys
from pathlib import Path

# Existing Flask app ka database connection reuse hoga
from app import app, get_db_connection

BASE_DIR = Path(__file__).resolve().parent
PDF_FOLDER = BASE_DIR / "static" / "uploads" / "pyq"

FOLDER_COURSES = {
    "bba": ("BBA", "Commerce"),
    "bbm_ib_": ("BBM International Business", "Commerce"),
    "bca": ("BCA", "Computer Applications"),
    "b_a_": ("BA", "Arts"),
    "b_sc__animation": ("B.Sc. Animation", "Science"),
    "b_sc__biotechnology": ("B.Sc. Biotechnology", "Science"),
    "b_sc__computer_science": ("B.Sc. Computer Science", "Science"),
    "mba": ("MBA", "Management"),
    "mbs": ("MBS", "Management"),
    "mca": ("MCA", "Computer Applications"),
    "mcm": ("MCM", "Management"),
    "mmm": ("MMM", "Management"),
    "mpm": ("MPM", "Management"),
    "m_a_": ("MA", "Arts"),
    "m_com": ("M.Com", "Commerce"),
    "m_ed_": ("M.Ed.", "Science"),
    "m_pharm": ("M.Pharm", "Medical and Health Sciences"),
    "t_e__engineering": ("Engineering", "Engineering"),
}

def slugify(value):
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-")

def get_metadata(filename):
    name = Path(filename).stem
    normalized = name.lower().replace("_", " ").replace("-", " ")

    year_match = re.search(r"\b(20\d{2})\b", normalized)
    year = int(year_match.group(1)) if year_match else 0

    sem_match = re.search(
        r"\b(?:semester|sem|s)\s*([1-8])\b",
        normalized
    )

    semester = int(sem_match.group(1)) if sem_match else None

    if semester is None:
        if re.search(r"\bfy\b|\bfirst year\b", normalized):
            semester = 1
        elif re.search(r"\bsy\b|\bsecond year\b", normalized):
            semester = 3
        elif re.search(r"\bty\b|\bthird year\b", normalized):
            semester = 5

    # Semester is required by the existing database.
    # Unknown semester is temporarily marked as 1 and flagged.
    semester_unknown = semester is None
    if semester is None:
        semester = 1

    subject = re.sub(r"20\d{2}", "", name)
    subject = re.sub(
        r"\b(fy|sy|ty|first year|second year|third year|semester|sem|pattern)\b",
        "",
        subject,
        flags=re.I
    )
    subject = re.sub(r"[_\-.]+", " ", subject)
    subject = re.sub(r"\s+", " ", subject).strip()

    if not subject:
        subject = name

    return subject[:200], semester, year, semester_unknown

def main():
    if not PDF_FOLDER.is_dir():
        print("ERROR: PDF folder not found:", PDF_FOLDER)
        return

    pdf_files = list(PDF_FOLDER.rglob("*.pdf"))
    print("PDF files found:", len(pdf_files))

    if not pdf_files:
        return

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT id, faculty_name
            FROM pyq_faculties
            WHERE is_active = 1
        """)

        faculties = {
            row["faculty_name"].lower(): row["id"]
            for row in cursor.fetchall()
        }

        inserted_courses = 0
        inserted_papers = 0
        skipped = 0

        for pdf in pdf_files:
            folder = pdf.parent.name.lower()

            if folder not in FOLDER_COURSES:
                print("SKIPPED - Unknown course folder:", pdf)
                skipped += 1
                continue

            course_name, faculty_name = FOLDER_COURSES[folder]
            faculty_id = faculties.get(faculty_name.lower())

            if not faculty_id:
                print("SKIPPED - Faculty not found:", faculty_name)
                skipped += 1
                continue

            course_slug = slugify(folder)

            cursor.execute("""
                SELECT id
                FROM pyq_courses
                WHERE slug = %s
                LIMIT 1
            """, (course_slug,))

            course = cursor.fetchone()

            if course:
                course_id = course["id"]
            else:
                cursor.execute("""
                    INSERT INTO pyq_courses
                    (
                        faculty_id, course_code, course_name,
                        slug, course_level, total_semesters,
                        description, is_active
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 1)
                """, (
                    faculty_id,
                    course_slug.upper()[:50],
                    course_name,
                    course_slug,
                    "PG" if folder.startswith("m_") or folder in
                    ("mba", "mca", "mcm", "mmm", "mpm", "mbs")
                    else "UG",
                    6,
                    "Automatically imported from existing PYQ PDF folder"
                ))

                course_id = cursor.lastrowid
                inserted_courses += 1

            relative_path = pdf.relative_to(BASE_DIR / "static")
            file_path = "/static/" + relative_path.as_posix()

            cursor.execute("""
                SELECT id
                FROM pyq_papers
                WHERE file_path = %s
                LIMIT 1
            """, (file_path,))

            if cursor.fetchone():
                continue

            subject, semester, year, semester_unknown = get_metadata(
                pdf.name
            )

            session_name = (
                "Auto-imported; semester unverified"
                if semester_unknown
                else "Uploaded PDF"
            )

            cursor.execute("""
                INSERT INTO pyq_papers
                (
                    course_name,
                    semester,
                    subject_name,
                    exam_year,
                    exam_session,
                    marks,
                    paper_pattern,
                    file_path
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                course_name,
                semester,
                subject,
                year,
                session_name,
                None,
                None,
                file_path
            ))

            inserted_papers += 1

        conn.commit()

        print("\n========== IMPORT COMPLETE ==========")
        print("PDF files found:", len(pdf_files))
        print("New courses created:", inserted_courses)
        print("New papers inserted:", inserted_papers)
        print("Skipped files:", skipped)
        print("=====================================")
        print("Year 0 means exam year was not detected.")
        print("Check semester-unverified records before publishing.")

    except Exception as error:
        conn.rollback()
        print("IMPORT FAILED:", error)
        raise

    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    with app.app_context():
        main()
