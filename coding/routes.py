import os
import time
import requests

from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash

coding_bp = Blueprint("coding", __name__, url_prefix="/coding")

JUDGE0_URL = os.getenv("JUDGE0_URL", "https://ce.judge0.com").rstrip("/")
JUDGE0_API_KEY = os.getenv("JUDGE0_API_KEY", "")

LANGUAGES = {
    "c": {"id": 50, "name": "C"},
    "cpp": {"id": 54, "name": "C++"},
    "java": {"id": 62, "name": "Java"},
    "python": {"id": 71, "name": "Python"},
    "javascript": {"id": 63, "name": "JavaScript"}
}

STARTER_CODE = {
    "c": '#include <stdio.h>\n\nint main() {\n    printf("Hello, World!");\n    return 0;\n}',
    "cpp": '#include <iostream>\nusing namespace std;\n\nint main() {\n    cout << "Hello, World!";\n    return 0;\n}',
    "java": 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello, World!");\n    }\n}',
    "python": 'print("Hello, World!")',
    "javascript": 'console.log("Hello, World!");'
}

PROBLEMS = [
    {
        "id": 1,
        "title": "Hello World",
        "difficulty": "Easy",
        "topic": "Basics",
        "description": "Write a program to print Hello, World! on the screen.",
        "input": "",
        "output": "Hello, World!"
    },
    {
        "id": 2,
        "title": "Add Two Numbers",
        "difficulty": "Easy",
        "topic": "Basic Mathematics",
        "description": "Read two integers and print their sum.",
        "input": "10 20",
        "output": "30"
    },
    {
        "id": 3,
        "title": "Even or Odd",
        "difficulty": "Easy",
        "topic": "Conditional Statements",
        "description": "Read an integer and print Even if it is even, otherwise print Odd.",
        "input": "7",
        "output": "Odd"
    },
    {
        "id": 4,
        "title": "Factorial",
        "difficulty": "Medium",
        "topic": "Loops",
        "description": "Read a non-negative integer and print its factorial.",
        "input": "5",
        "output": "120"
    },
    {
        "id": 5,
        "title": "Reverse a Number",
        "difficulty": "Medium",
        "topic": "Loops",
        "description": "Read an integer and print its digits in reverse order.",
        "input": "1234",
        "output": "4321"
    }
}


def get_auth_user():
    return session.get("user_id")


@coding_bp.route("/")
def index():
    if not get_auth_user():
        flash("Please login to access Coding Practice.", "warning")
        return redirect(url_for("login"))

    difficulty = request.args.get("difficulty", "").strip()

    problems = PROBLEMS

    if difficulty:
        problems = [
            problem for problem in PROBLEMS
            if problem["difficulty"].lower() == difficulty.lower()
        ]

    return render_template(
        "coding/index.html",
        problems=problems,
        selected_difficulty=difficulty
    )


@coding_bp.route("/editor")
def editor():
    if not get_auth_user():
        flash("Please login first.", "warning")
        return redirect(url_for("login"))

    problem_id = request.args.get("problem", type=int)
    language = request.args.get("language", "python").lower()

    if language not in LANGUAGES:
        language = "python"

    problem = next(
        (p for p in PROBLEMS if p["id"] == problem_id),
        PROBLEMS[0]
    )

    return render_template(
        "coding/editor.html",
        problem=problem,
        language=language,
        starter_code=STARTER_CODE[language],
        languages=LANGUAGES
    )


@coding_bp.route("/api/languages")
def get_languages():
    if not get_auth_user():
        return jsonify({"error": "Unauthorized"}), 401

    return jsonify(LANGUAGES)


@coding_bp.route("/api/run", methods=["POST"])
def run_code():
    if not get_auth_user():
        return jsonify({"error": "Please login first."}), 401

    data = request.get_json(silent=True) or {}

    source_code = data.get("source_code", "")
    language = data.get("language", "python").lower()
    stdin = data.get("stdin", "")

    if not source_code.strip():
        return jsonify({"error": "Please write some code first."}), 400

    if language not in LANGUAGES:
        return jsonify({"error": "Unsupported programming language."}), 400

    if len(source_code) > 50000:
        return jsonify({"error": "Code size limit exceeded."}), 400

    if len(stdin) > 10000:
        return jsonify({"error": "Input size limit exceeded."}), 400

    headers = {"Content-Type": "application/json"}

    if JUDGE0_API_KEY:
        headers["X-Auth-Token"] = JUDGE0_API_KEY

    payload = {
        "source_code": source_code,
        "language_id": LANGUAGES[language]["id"],
        "stdin": stdin,
        "cpu_time_limit": 5,
        "wall_time_limit": 10,
        "memory_limit": 128000
    }

    try:
        response = requests.post(
            f"{JUDGE0_URL}/submissions?base64_encoded=false&wait=false",
            json=payload,
            headers=headers,
            timeout=15
        )

        response.raise_for_status()
        result = response.json()
        token = result.get("token")

        if not token:
            return jsonify({"error": "Compiler did not return a submission token."}), 502

        final_result = None

        for _ in range(15):
            time.sleep(1)

            check_response = requests.get(
                f"{JUDGE0_URL}/submissions/{token}?base64_encoded=false",
                headers=headers,
                timeout=15
            )

            check_response.raise_for_status()
            final_result = check_response.json()

            status_id = final_result.get("status", {}).get("id")

            if status_id not in (1, 2):
                break

        if not final_result:
            return jsonify({"error": "Unable to retrieve execution result."}), 502

        status = final_result.get("status", {}).get("description", "Unknown")

        return jsonify({
            "success": True,
            "status": status,
            "stdout": final_result.get("stdout") or "",
            "stderr": final_result.get("stderr") or "",
            "compile_output": final_result.get("compile_output") or "",
            "time": final_result.get("time"),
            "memory": final_result.get("memory"),
            "message": final_result.get("message") or ""
        })

    except requests.Timeout:
        return jsonify({"error": "Compiler request timed out. Please try again."}), 504

    except requests.RequestException:
        return jsonify({"error": "Compiler service is currently unavailable."}), 502