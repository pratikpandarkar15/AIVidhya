from flask import Blueprint, render_template, session, redirect, url_for, flash, request, jsonify
from backend import db
from google.cloud.firestore_v1.base_query import FieldFilter
from firebase_admin import firestore
import requests
import os
import re

# --- Imports for Data Science & New Features ---
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity
from youtube_transcript_api import YouTubeTranscriptApi
import spacy
import random

# --- Load the NLP models once when the server starts ---
print("Loading NLP models...")
video_search_model = SentenceTransformer('all-MiniLM-L6-v2')
quiz_model = spacy.load("en_core_web_md")
print("NLP models loaded.")

my_courses_bp = Blueprint('my_courses', __name__)

# ----------------------------- HELPER FUNCTIONS -----------------------------

def get_semantically_best_video(lesson: dict) -> str:
    """Finds the most semantically relevant YouTube video for a given lesson."""
    YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY")
    if not YOUTUBE_API_KEY:
        return ""

    search_query = f"{lesson.get('topic', '')} tutorial"
    lesson_text = f"{lesson.get('topic', '')}: {lesson.get('description', '')}"

    try:
        search_url = f"https://www.googleapis.com/youtube/v3/search?part=snippet&q={search_query}&type=video&maxResults=5&key={YOUTUBE_API_KEY}"
        response = requests.get(search_url)
        response.raise_for_status()
        search_results = response.json().get('items', [])
        if not search_results:
            return ""

        lesson_embedding = video_search_model.encode([lesson_text])
        video_texts = [f"{item['snippet']['title']}: {item['snippet']['description']}" for item in search_results]
        video_embeddings = video_search_model.encode(video_texts)

        similarities = cosine_similarity(lesson_embedding, video_embeddings)[0]
        best_match_index = similarities.argmax()
        best_video_id = search_results[best_match_index]['id']['videoId']
        
        # Return an embeddable URL
        return f"https://www.youtube.com/embed/{best_video_id}"

    except Exception as e:
        print(f"Semantic video search error: {e}")
        return ""


def get_transcript_for_lesson(lesson_id: str) -> str:
    """Fetches the transcript for a lesson's YouTube video."""
    lesson_doc = db.collection('lessons').document(lesson_id).get()
    if not lesson_doc.exists:
        return ""
    
    video_url = lesson_doc.to_dict().get('youtube_link', '')
    if video_url and 'embed' in video_url:
        video_id = video_url.split('/embed/')[-1]
        try:
            transcript_list = YouTubeTranscriptApi.get_transcript(video_id)
            return " ".join([item['text'] for item in transcript_list])
        except Exception as e:
            print(f"Could not get transcript for video {video_id}: {e}")
            return None # Return None to indicate a fetch error
    return ""
"""
def generate_quiz_with_nlp(text: str, num_questions: int = 5) -> dict:
    doc = quiz_model(text)
    
    candidate_sents = [sent for sent in doc.sents if 10 < len(sent.text.split()) < 50 and sent.ents]
    num_questions = min(num_questions, len(candidate_sents))
    if num_questions == 0:
        return {"quiz": []}

    selected_sents = random.sample(candidate_sents, num_questions)
    quiz = []
    for sent in selected_sents:
        answer_entity = random.choice(sent.ents)
        answer = answer_entity.text
        question = sent.text.replace(answer, "_______")
        
        distractors = [ent.text for ent in doc.ents if ent.label_ == answer_entity.label_ and ent.text != answer]
        if len(distractors) < 3:
            answer_token = quiz_model(answer)[0]
            if answer_token.has_vector:
                similar_words = [token.text for token in doc if token.is_noun and token.has_vector and token.similarity(answer_token) > 0.6]
                distractors.extend(similar_words)
        
        final_distractors = list(set(distractors))
        if answer in final_distractors:
            final_distractors.remove(answer)
        
        options = random.sample(final_distractors, min(3, len(final_distractors))) + [answer]
        random.shuffle(options)
        
        quiz.append({"question": question, "options": options, "answer": answer})
        
    return {"quiz": quiz}
"""
# ----------------------------- PAGE ROUTES -----------------------------

@my_courses_bp.route('/my-courses')
def list_my_courses():
    if 'user_id' not in session: return redirect(url_for('login.login'))
    
    try:
        user_id = session['user_id']
        plans_ref = db.collection('plans').where(filter=FieldFilter('userId', '==', user_id)).order_by('creation_date', direction=firestore.Query.DESCENDING).stream()
        user_plans = [plan.to_dict() | {'id': plan.id} for plan in plans_ref]
        return render_template('my_courses_list.html', plans=user_plans)
    except Exception as e:
        print(f"My Courses List Error: {e}")
        return redirect(url_for('dashboard.show_dashboard'))

@my_courses_bp.route('/my-courses/<string:plan_id>')
def course_details(plan_id):
    if 'user_id' not in session:
        return redirect(url_for('login.login'))
    
    try:
        plan_doc = db.collection('plans').document(plan_id).get()
        if not plan_doc.exists or plan_doc.to_dict().get('userId') != session['user_id']:
            return redirect(url_for('my_courses.list_my_courses'))
        
        plan_data = plan_doc.to_dict()
        modules_ref = db.collection('modules').where(filter=FieldFilter('planId', '==', plan_id)).order_by('module_number').stream()
        
        modules_with_lessons, all_lessons_flat = [], []
        for module in modules_ref:
            module_data = module.to_dict()
            lessons_ref = db.collection('lessons').where(filter=FieldFilter('moduleId', '==', module.id)).order_by('day_of_plan').stream()
            module_data['lessons'] = [lesson.to_dict() | {'id': lesson.id} for lesson in lessons_ref]
            modules_with_lessons.append(module_data)
            all_lessons_flat.extend(module_data['lessons'])

        notes_ref = db.collection('notes').where(filter=FieldFilter('planId', '==', plan_id)).order_by('created_at', direction=firestore.Query.DESCENDING).stream()
        user_notes = []
        for note in notes_ref:
            note_data = note.to_dict()
            for lesson in all_lessons_flat:
                if lesson['id'] == note_data.get('lessonId'):
                    note_data['topic'] = lesson['topic']
                    break
            user_notes.append(note_data)

        return render_template('my_course.html', 
                               plan=plan_data, 
                               modules=modules_with_lessons, 
                               lessons=all_lessons_flat,
                               notes=user_notes, 
                               plan_id=plan_id)
    except Exception as e:
        print(f"Course Detail Error: {e}")
        return redirect(url_for('my_courses.list_my_courses'))

# ----------------------------- API ROUTES -----------------------------
@my_courses_bp.route('/api/get-video-for-lesson/<string:lesson_id>', methods=['POST'])
def get_video_for_lesson(lesson_id):
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401
    
    try:
        lesson_ref = db.collection('lessons').document(lesson_id)
        lesson_doc = lesson_ref.get()
        
        # Create document if it doesn't exist
        if not lesson_doc.exists:
            lesson_ref.set({
                'created_at': firestore.SERVER_TIMESTAMP,
                'status': 'Pending',
                'youtube_link': ''  # Initialize empty link
            })
            return jsonify({
                'status': 'error',
                'message': 'New lesson document created. Please try again.'
            }), 404

        lesson_data = lesson_doc.to_dict()
        
        # Return existing link if valid
        if lesson_data.get('youtube_link'):
            return jsonify({
                'status': 'success',
                'video_url': lesson_data['youtube_link'],
                'from_cache': True
            })

        # Find and save new video
        video_url = get_semantically_best_video(lesson_data)
        if not video_url:
            return jsonify({
                'status': 'error',
                'message': 'No suitable video found'
            }), 404

        # Update document with merge=True to preserve other fields
        lesson_ref.set({
            'youtube_link': video_url,
            'last_updated': firestore.SERVER_TIMESTAMP
        }, merge=True)
        
        return jsonify({
            'status': 'success',
            'video_url': video_url,
            'from_cache': False
        })

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@my_courses_bp.route('/api/lessons/<string:lesson_id>/ensure-video', methods=['POST'])
def ensure_video_link(lesson_id):
    """Endpoint to verify and fix missing video links"""
    try:
        lesson_ref = db.collection('lessons').document(lesson_id)
        lesson_data = lesson_ref.get().to_dict()
        
        if not lesson_data:
            return jsonify({'status': 'error', 'message': 'Lesson not found'}), 404

        # If link exists and is valid
        if lesson_data.get('youtube_link'):
            return jsonify({
                'status': 'success',
                'action': 'existing_link',
                'video_url': lesson_data['youtube_link']
            })

        # Generate and save new link
        video_url = get_semantically_best_video(lesson_data)
        if not video_url:
            return jsonify({
                'status': 'error',
                'message': 'No suitable video found'
            }), 404

        lesson_ref.set({'youtube_link': video_url}, merge=True)
        return jsonify({
            'status': 'success',
            'action': 'new_link_generated',
            'video_url': video_url
        })

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@my_courses_bp.route('/api/lessons/<string:lesson_id>', methods=['GET'])
def get_lesson(lesson_id):
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401
    
    try:
        lesson_doc = db.collection('lessons').document(lesson_id).get()
        if not lesson_doc.exists:
            return jsonify({'status': 'error', 'message': 'Lesson not found'}), 404
        
        lesson_data = lesson_doc.to_dict()
        return jsonify({
            'status': 'success',
            'lesson': {
                'id': lesson_id,
                'topic': lesson_data.get('topic'),
                'description': lesson_data.get('description'),
                'youtube_link': lesson_data.get('youtube_link'),
                'status': lesson_data.get('status', 'Not Started')
            }
        })
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
    



@my_courses_bp.route('/api/lesson/<string:lesson_id>/transcript', methods=['POST'])
def get_transcript(lesson_id):
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401
    
    try:
        transcript_list = YouTubeTranscriptApi.get_transcript(
            video_id,
            languages=['en'],
            preserve_formatting=True
        )
        
        # Format with timestamps
        formatted_transcript = []
        for segment in transcript_list:
            mins = int(segment['start'] // 60)
            secs = int(segment['start'] % 60)
            formatted_transcript.append(
                f"[{mins:02d}:{secs:02d}] {segment['text']}"
            )
            
        return "\n".join(formatted_transcript)
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500@my_courses_bp.route('/api/lesson/<string:lesson_id>/transcript', methods=['POST'])
def get_transcript(lesson_id):
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401

    try:
        # 1. Verify lesson exists and get video URL
        lesson_ref = db.collection('lessons').document(lesson_id)
        lesson_doc = lesson_ref.get()
        
        if not lesson_doc.exists:
            return jsonify({'status': 'error', 'message': 'Lesson not found'}), 404

        lesson_data = lesson_doc.to_dict()
        video_url = lesson_data.get('youtube_link', '')

        # 2. Auto-fetch video if missing
        if not video_url:
            video_response = get_video_for_lesson(lesson_id)
            if not video_response.get('video_url'):
                return jsonify({
                    'status': 'error', 
                    'message': 'No video available for transcript'
                }), 404
            video_url = video_response['video_url']

        # 3. Extract video ID with robust parsing
        video_id = None
        url_patterns = [
            r'(?:youtube\.com\/(?:[^\/]+\/.+\/|(?:v|e(?:mbed)?)\/|youtu\.be\/)([^"&?\/\s]{11})',
            r'youtube\.com\/embed\/([^?]+)'
        ]
        
        for pattern in url_patterns:
            match = re.search(pattern, video_url)
            if match:
                video_id = match.group(1)
                break

        if not video_id:
            return jsonify({
                'status': 'error',
                'message': 'Invalid YouTube URL format'
            }), 400

        # 4. Get transcript with enhanced error handling
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
            transcript_list = YouTubeTranscriptApi.get_transcript(
                video_id,
                languages=['en'],
                preserve_formatting=True
            )
            
            # Format with timestamps and paragraph grouping
            formatted = []
            current_paragraph = []
            
            for i, segment in enumerate(transcript_list):
                mins, secs = divmod(int(segment['start']), 60)
                timestamp = f"[{mins:02d}:{secs:02d}]"
                current_paragraph.append(segment['text'])
                
                # Group every 3 sentences or at natural breaks
                if (i+1) % 3 == 0 or i == len(transcript_list)-1:
                    formatted.append(f"{timestamp} {current_paragraph.join(' ')}")
                    current_paragraph = []
            
            return jsonify({
                'status': 'success',
                'transcript': '\n'.join(formatted),
                'video_id': video_id
            })

        except Exception as e:
            error_msg = str(e)
            if "subtitles are disabled" in error_msg:
                return jsonify({
                    'status': 'success',
                    'transcript': None,
                    'message': 'Captions disabled for this video'
                })
            return jsonify({
                'status': 'error',
                'message': f'Transcript error: {error_msg}'
            }), 500

    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': f'Server error: {str(e)}'
        }), 500
"""
@my_courses_bp.route('/api/lesson/<string:lesson_id>/generate-quiz', methods=['POST'])
def generate_quiz(lesson_id):
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401
    
    transcript = get_transcript_for_lesson(lesson_id)
    if not transcript or len(transcript.split()) < 50:
        return jsonify({"status": "error", "message": "Not enough content to generate a quiz."}), 400
    
    quiz_data = generate_quiz_with_nlp(transcript)
    if not quiz_data or not quiz_data['quiz']:
        return jsonify({"status": "error", "message": "Failed to generate quiz from content."}), 500
        
    return jsonify({"status": "success", "quiz": quiz_data['quiz']})
"""
@my_courses_bp.route('/api/lessons/<string:lesson_id>/status', methods=['POST'])
def update_lesson_status(lesson_id):
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401
    
    try:
        new_status = request.get_json().get('status')
        db.collection('lessons').document(lesson_id).update({'status': new_status})
        return jsonify({'status': 'success'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

# In backend/routes/my_courses_route.py
@my_courses_bp.route('/api/lessons/<string:lesson_id>/notes', methods=['GET'])
def get_notes_for_lesson(lesson_id):
    """API endpoint to fetch all notes for a specific lesson."""
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401
    
    try:
        # Query Firestore for notes linked to this lesson AND this user
        notes_ref = db.collection('notes').where(filter=FieldFilter('lessonId', '==', lesson_id)).where(filter=FieldFilter('userId', '==', session['user_id'])).stream()
        
        # Create a list of notes from the query results
        notes = [note.to_dict() | {'id': note.id} for note in notes_ref]
        
        return jsonify({'status': 'success', 'notes': notes})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@my_courses_bp.route('/api/my-courses/<string:plan_id>/add-note', methods=['POST'])
def add_note(plan_id):
    """API endpoint for saving a new note."""
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401
    
    try:
        data = request.get_json()
        
        # --- Server-side validation ---
        title = data.get('title', '').strip()
        body = data.get('body', '').strip()
        lesson_id = data.get('lessonId')

        if not all([title, body, lesson_id]):
            return jsonify({'status': 'error', 'message': 'Title, body, and a linked lesson are required.'}), 400
        # --- End of validation ---

        note_data = {
            "userId": session['user_id'],
            "planId": plan_id,
            "lessonId": lesson_id,
            "title": title,
            "body": body,
            "created_at": firestore.SERVER_TIMESTAMP
        }
        
        # Add the new note to the 'notes' collection
        update_time, note_ref = db.collection('notes').add(note_data)
        
        return jsonify({'status': 'success', 'message': 'Note saved!', 'noteId': note_ref.id})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500