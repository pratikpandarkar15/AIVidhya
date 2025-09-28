from flask import Blueprint, render_template, request, redirect, session, flash, url_for
from werkzeug.security import check_password_hash
from backend import db  # Import the Firestore 'db' object from __init__.py

login_bp = Blueprint('login', __name__)

@login_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        # --- 1. Fetch Form Data (Same as before) ---
        login_type = request.form.get('loginType')
        login_value = request.form.get('login_value', '').strip()
        auth_type = request.form.get('authType')
        auth_value = request.form.get('auth_value', '').strip()

        # --- Basic Validation (Same as before) ---
        if not all([login_type, login_value, auth_type, auth_value]):
            flash("Please fill all fields", "danger")
            return redirect(url_for('login.login'))

        try:
            # --- 2. Find the User (Firestore Method) ---
            users_ref = db.collection('users')
            user_query = None

            # Build the query based on the selected login type
            if login_type == 'loginUsername':
                user_query = users_ref.where('username', '==', login_value).limit(1).stream()
            elif login_type == 'loginEmail':
                user_query = users_ref.where('email', '==', login_value).limit(1).stream()
            elif login_type == 'loginPhone':
                user_query = users_ref.where('phone_number', '==', login_value).limit(1).stream()
            
            # Get the first document from the query result
            user_doc = next(user_query, None)

            if user_doc:
                user_data = user_doc.to_dict() # Convert the document to a Python dictionary
                
                # --- 3. Verify Password (Same as before) ---
                if check_password_hash(user_data.get('password_hash', ''), auth_value):
                    # --- 4. Set Session Data (Using Firestore ID) ---
                    session['user_id'] = user_doc.id  # Use the Firestore document ID
                    session['username'] = user_data.get('username')
                    session['name'] = f"{user_data.get('first_name')} {user_data.get('last_name')}"
                    
                    flash("Login successful!", "success")
                    # --- THIS IS THE CHANGED LINE ---
                    return redirect(url_for('start_plan.show_start_plan'))
            
            # If user_doc is None or password check fails, show the same error
            flash("Invalid credentials. Please try again.", "danger")

        except Exception as e:
            flash(f"An error occurred: {e}", "danger")
            print(f"Firebase Login Error: {e}")

        return redirect(url_for('login.login'))
        
    return render_template('login.html')