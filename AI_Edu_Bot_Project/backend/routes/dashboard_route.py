from flask import Blueprint, render_template, session, redirect, url_for, flash
from backend import db  # Import the Firestore 'db' object

dashboard_bp = Blueprint('dashboard', __name__)

@dashboard_bp.route('/dashboard')
def show_dashboard():
    # 1. Check if the user is logged in (same as before)
    if 'user_id' not in session:
        flash("You must be logged in to view the dashboard.", "warning")
        return redirect(url_for('login.login'))
    
    try:
        user_id = session['user_id']
        
        # 2. Fetch user's profile data from Firestore
        user_doc = db.collection('users').document(user_id).get()
        if not user_doc.exists:
            flash("User not found!", "danger")
            return redirect(url_for('login.login'))
        
        user_data = user_doc.to_dict()

        # 3. Fetch user's plans and count them
        plans_query = db.collection('plans').where('userId', '==', user_id).stream()
        # Convert query result to a list to easily get the count
        plans_list = list(plans_query)
        plan_count = len(plans_list)
        
        # You can add more complex queries here later for things like:
        # - Total lessons completed
        # - Next upcoming lesson

        # 4. Pass the fetched data to the template
        return render_template(
            'dashboard.html',
            user=user_data,
            plan_count=plan_count
        )

    except Exception as e:
        flash("An error occurred while loading the dashboard.", "error")
        print(f"Dashboard Error: {e}")
        return redirect(url_for('index')) # Redirect to home page on error