from flask import Blueprint, request, render_template, redirect, flash, url_for
from werkzeug.security import generate_password_hash
from backend import db  # Import the Firestore 'db' object from __init__.py

register_bp = Blueprint('register', __name__)

@register_bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        # --- 1. Fetch Form Data (This part is the same) ---
        first_name = request.form.get('first_name', '').strip()
        last_name = request.form.get('last_name', '').strip()
        dob = request.form.get('date_of_birth', '').strip()
        education = request.form.get('education', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone_number', '').strip()
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        confirm_password = request.form.get('confirm_password', '').strip()

        # --- Validation (This part is the same) ---
        if not all([first_name, last_name, dob, education, email, phone, username, password, confirm_password]):
            flash('Please fill out all required fields.', 'error')
            return redirect(url_for('register.register'))

        if password != confirm_password:
            flash('Passwords do not match. Please try again.', 'error')
            return redirect(url_for('register.register'))

        try:
            # --- 2. Check for Duplicate Users (Firestore Method) ---
            users_ref = db.collection('users') # Get a reference to the 'users' collection
            
            # Query for existing email or username
            email_check = users_ref.where('email', '==', email).limit(1).stream()
            username_check = users_ref.where('username', '==', username).limit(1).stream()

            if next(email_check, None):
                flash('An account with this email already exists.', 'error')
                return redirect(url_for('register.register'))
            if next(username_check, None):
                flash('This username is already taken.', 'error')
                return redirect(url_for('register.register'))
                
            # --- 3. Create a New User Document (Firestore Method) ---
            hashed_password = generate_password_hash(password)
            
            # Create a dictionary (like a JSON object) of the user's data
            new_user_data = {
                'first_name': first_name,
                'last_name': last_name,
                'date_of_birth': dob,
                'education': education,
                'email': email,
                'phone_number': phone,
                'username': username,
                'password_hash': hashed_password
            }
            
            # Add the new user data as a new document in the 'users' collection.
            # We use the unique email as the ID for the document.
            users_ref.document(email).set(new_user_data)

            flash('Registration successful! You can now log in.', 'success')
            return redirect(url_for('login.login'))

        except Exception as e:
            flash(f"An error occurred: {e}", 'error')
            print(f"Firebase Error: {e}") # Log the error for debugging
            return redirect(url_for('register.register'))

    # For a GET request, just show the page
    return render_template('register.html')