from flask import Flask, render_template, request, redirect, url_for, session, jsonify, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os
from datetime import datetime
from database import init_db, get_db_connection
from gemini_helper import (
    extract_text_from_resume, 
    generate_subjective_questions, 
    generate_mcq_questions,
    evaluate_answer,
    generate_final_report
)
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch

app = Flask(__name__)
app.secret_key = 'your_secret_key_here'
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

init_db()

@app.route('/')
def index():
    return redirect(url_for('about'))

@app.route('/about')
def about():
    return render_template('about.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        role = request.form['role']
        
        conn = get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE email = ? AND role = ?', (email, role)).fetchone()
        conn.close()
        
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['name'] = user['name']
            session['role'] = user['role']
            
            if role == 'candidate':
                return redirect(url_for('candidate_dashboard'))
            else:
                return redirect(url_for('hr_dashboard'))
        else:
            return render_template('login.html', error='Invalid credentials')
    
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = generate_password_hash(request.form['password'])
        phone = request.form.get('phone', '')
        skills = request.form.get('skills', '')
        role = request.form['role']
        
        conn = get_db_connection()
        try:
            conn.execute(
                'INSERT INTO users (name, email, password, role, phone, skills) VALUES (?, ?, ?, ?, ?, ?)',
                (name, email, password, role, phone, skills)
            )
            conn.commit()
            conn.close()
            return redirect(url_for('login'))
        except:
            conn.close()
            return render_template('signup.html', error='Email already exists')
    
    return render_template('signup.html')

@app.route('/candidate_dashboard')
def candidate_dashboard():
    if 'user_id' not in session or session['role'] != 'candidate':
        return redirect(url_for('login'))
    
    return render_template('candidate_dashboard.html', name=session['name'])

@app.route('/hr_dashboard')
def hr_dashboard():
    if 'user_id' not in session or session['role'] != 'hr':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    candidates = conn.execute('''
        SELECT u.id, u.name, u.email, u.skills, COUNT(i.id) as interview_count
        FROM users u
        LEFT JOIN interviews i ON u.id = i.user_id
        WHERE u.role = 'candidate'
        GROUP BY u.id
    ''').fetchall()
    
    total_candidates = conn.execute('SELECT COUNT(*) FROM users WHERE role = "candidate"').fetchone()[0]
    completed_interviews = conn.execute('SELECT COUNT(*) FROM interviews WHERE status = "completed"').fetchone()[0]
    pending_interviews = conn.execute('SELECT COUNT(*) FROM interviews WHERE status = "pending"').fetchone()[0]
    
    conn.close()
    
    return render_template('hr_dashboard.html', 
                         name=session['name'],
                         candidates=candidates,
                         total_candidates=total_candidates,
                         completed_interviews=completed_interviews,
                         pending_interviews=pending_interviews)

@app.route('/interview_setup', methods=['GET', 'POST'])
def interview_setup():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        position = request.form['position']
        role = request.form['role']
        answer_mode = request.form['answer_mode']
        resume_file = request.files['resume']
        
        if resume_file:
            filename = secure_filename(resume_file.filename)
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            resume_file.save(filepath)
            
            resume_text = extract_text_from_resume(filepath)
            questions = generate_subjective_questions(resume_text, position, role)
            
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO interviews (user_id, position, role, resume_path, interview_type, answer_mode)
                VALUES (?, ?, ?, ?, 'full', ?)
            ''', (session['user_id'], position, role, filepath, answer_mode))
            interview_id = cursor.lastrowid
            
            for q in questions:
                cursor.execute('''
                    INSERT INTO questions (interview_id, question_number, question_text, question_type)
                    VALUES (?, ?, ?, 'subjective')
                ''', (interview_id, q['question_number'], q['question_text']))
            
            conn.commit()
            conn.close()
            
            session['interview_id'] = interview_id
            session['current_question'] = 1
            session['resume_text'] = resume_text
            
            return redirect(url_for('interview'))
    
    return render_template('interview_setup.html')

@app.route('/interview')
def interview():
    if 'interview_id' not in session:
        return redirect(url_for('interview_setup'))
    
    conn = get_db_connection()
    interview = conn.execute('SELECT * FROM interviews WHERE id = ?', (session['interview_id'],)).fetchone()
    question = conn.execute('''
        SELECT * FROM questions WHERE interview_id = ? AND question_number = ?
    ''', (session['interview_id'], session['current_question'])).fetchone()
    conn.close()
    
    if not question:
        return redirect(url_for('generate_report'))
    
    return render_template('interview.html', 
                         position=interview['position'],
                         question=question['question_text'],
                         answer_mode=interview['answer_mode'])

@app.route('/submit_answer', methods=['POST'])
def submit_answer():
    if 'interview_id' not in session:
        return jsonify({'error': 'No active interview'}), 400
    
    mode = request.form['mode']
    question_number = int(request.form['question_number'])
    
    conn = get_db_connection()
    question = conn.execute('''
        SELECT * FROM questions WHERE interview_id = ? AND question_number = ?
    ''', (session['interview_id'], question_number)).fetchone()
    
    answer_text = None
    audio_path = None
    video_path = None
    
    if mode == 'text':
        answer_text = request.form['answer_text']
    elif mode == 'audio':
        audio_file = request.files['audio']
        filename = secure_filename(f"audio_{session['interview_id']}_{question_number}.wav")
        audio_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        audio_file.save(audio_path)
    elif mode == 'video':
        video_file = request.files['video']
        filename = secure_filename(f"video_{session['interview_id']}_{question_number}.webm")
        video_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        video_file.save(video_path)
    
    evaluation = evaluate_answer(question['question_text'], answer_text or "Audio/Video answer", session.get('resume_text', ''))
    
    conn.execute('''
        INSERT INTO responses (question_id, answer_text, audio_path, video_path, answer_score, feedback)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (question['id'], answer_text, audio_path, video_path, evaluation['score'], evaluation['feedback']))
    conn.commit()
    conn.close()
    
    session['current_question'] += 1
    
    if session['current_question'] > 10:
        return jsonify({'completed': True})
    
    conn = get_db_connection()
    next_question = conn.execute('''
        SELECT * FROM questions WHERE interview_id = ? AND question_number = ?
    ''', (session['interview_id'], session['current_question'])).fetchone()
    conn.close()
    
    return jsonify({
        'completed': False,
        'next_question': next_question['question_text']
    })

@app.route('/skip_question', methods=['POST'])
def skip_question():
    session['current_question'] += 1
    
    if session['current_question'] > 10:
        return jsonify({'completed': True})
    
    conn = get_db_connection()
    next_question = conn.execute('''
        SELECT * FROM questions WHERE interview_id = ? AND question_number = ?
    ''', (session['interview_id'], session['current_question'])).fetchone()
    conn.close()
    
    return jsonify({
        'completed': False,
        'next_question': next_question['question_text']
    })

@app.route('/generate_report')
def generate_report():
    if 'interview_id' not in session:
        return redirect(url_for('candidate_dashboard'))
    
    conn = get_db_connection()
    
    questions = conn.execute('''
        SELECT q.question_text, r.answer_text, r.answer_score, r.feedback
        FROM questions q
        LEFT JOIN responses r ON q.id = r.question_id
        WHERE q.interview_id = ?
        ORDER BY q.question_number
    ''', (session['interview_id'],)).fetchall()
    
    question_texts = [q['question_text'] for q in questions]
    answers = [q['answer_text'] or 'Audio/Video answer' for q in questions]
    scores = [float(q['answer_score']) if q['answer_score'] is not None else 0.0 for q in questions]
    
    report = generate_final_report(question_texts, answers, scores)
    
    total_score = float(report['total_score']) if report['total_score'] is not None else 0.0
    strengths = str(report['strengths'])
    weaknesses = str(report['weaknesses'])
    summary = str(report['summary'])
    
    conn.execute('''
        UPDATE interviews 
        SET total_score = ?, strengths = ?, weaknesses = ?, summary = ?, status = 'completed', completed_at = ?
        WHERE id = ?
    ''', (total_score, strengths, weaknesses, summary, datetime.now().isoformat(), session['interview_id']))
    conn.commit()
    conn.close()
    
    return redirect(url_for('report'))

@app.route('/report')
def report():
    if 'interview_id' not in session:
        return redirect(url_for('candidate_dashboard'))
    
    conn = get_db_connection()
    interview = conn.execute('SELECT * FROM interviews WHERE id = ?', (session['interview_id'],)).fetchone()
    
    questions = conn.execute('''
        SELECT q.question_text, r.answer_text, r.answer_score, r.feedback
        FROM questions q
        LEFT JOIN responses r ON q.id = r.question_id
        WHERE q.interview_id = ?
        ORDER BY q.question_number
    ''', (session['interview_id'],)).fetchall()
    conn.close()
    
    question_answers = []
    for q in questions:
        question_answers.append({
            'question': q['question_text'],
            'answer': q['answer_text'] or 'Audio/Video answer',
            'score': q['answer_score'] or 0,
            'feedback': q['feedback'] or 'No feedback'
        })
    
    strengths = interview['strengths'].split('.') if interview['strengths'] else []
    weaknesses = interview['weaknesses'].split('.') if interview['weaknesses'] else []
    
    return render_template('report.html',
                         interview_id=interview['id'],
                         position=interview['position'],
                         date=interview['created_at'],
                         total_score=interview['total_score'],
                         questions_answered=len(questions),
                         interview_mode=interview['answer_mode'],
                         strengths=[s.strip() for s in strengths if s.strip()],
                         weaknesses=[w.strip() for w in weaknesses if w.strip()],
                         summary=interview['summary'],
                         question_answers=question_answers)

@app.route('/chatbot')
def chatbot():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    return render_template('chatbot.html')

@app.route('/chatbot_upload_resume', methods=['POST'])
def chatbot_upload_resume():
    resume_file = request.files['resume']
    
    if resume_file:
        filename = secure_filename(resume_file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        resume_file.save(filepath)
        
        resume_text = extract_text_from_resume(filepath)
        questions = generate_mcq_questions(resume_text)
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO chatbot_interviews (user_id, resume_path)
            VALUES (?, ?)
        ''', (session['user_id'], filepath))
        chatbot_interview_id = cursor.lastrowid
        
        questions_with_ids = []
        for q in questions:
            cursor.execute('''
                INSERT INTO chatbot_questions (chatbot_interview_id, question_number, question_text, 
                                             option_a, option_b, option_c, option_d, correct_option)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (chatbot_interview_id, q['question_number'], q['question_text'],
                  q['option_a'], q['option_b'], q['option_c'], q['option_d'], q['correct_option']))
            
            question_id = cursor.lastrowid
            q['id'] = question_id
            questions_with_ids.append(q)
        
        conn.commit()
        conn.close()
        
        session['chatbot_interview_id'] = chatbot_interview_id
        
        return jsonify({
            'questions': questions_with_ids,
            'interview_id': chatbot_interview_id
        })
    
    return jsonify({'error': 'No file uploaded'}), 400

@app.route('/chatbot_submit_answer', methods=['POST'])
def chatbot_submit_answer():
    data = request.json
    question_id = data['question_id']
    selected_option = data['selected_option']
    
    conn = get_db_connection()
    question = conn.execute('SELECT * FROM chatbot_questions WHERE id = ?', (question_id,)).fetchone()
    
    is_correct = selected_option == question['correct_option']
    
    conn.execute('''
        UPDATE chatbot_questions 
        SET selected_option = ?, is_correct = ?
        WHERE id = ?
    ''', (selected_option, is_correct, question_id))
    conn.commit()
    conn.close()
    
    return jsonify({
        'is_correct': is_correct,
        'correct_option': question['correct_option']
    })

@app.route('/chatbot_complete', methods=['POST'])
def chatbot_complete():
    if 'chatbot_interview_id' not in session:
        return jsonify({'error': 'No active chatbot interview'}), 400
    
    conn = get_db_connection()
    
    questions = conn.execute('''
        SELECT * FROM chatbot_questions WHERE chatbot_interview_id = ?
    ''', (session['chatbot_interview_id'],)).fetchall()
    
    correct_count = sum(1 for q in questions if q['is_correct'])
    total_score = (correct_count / len(questions)) * 100
    
    feedback = f"You answered {correct_count} out of {len(questions)} questions correctly."
    
    conn.execute('''
        UPDATE chatbot_interviews 
        SET total_score = ?, feedback = ?
        WHERE id = ?
    ''', (total_score, feedback, session['chatbot_interview_id']))
    conn.commit()
    conn.close()
    
    return jsonify({
        'score': correct_count,
        'total': len(questions),
        'percentage': round(total_score, 1)
    })

@app.route('/chatbot_report')
def chatbot_report():
    if 'chatbot_interview_id' not in session:
        return redirect(url_for('candidate_dashboard'))
    
    conn = get_db_connection()
    interview = conn.execute('SELECT * FROM chatbot_interviews WHERE id = ?', 
                           (session['chatbot_interview_id'],)).fetchone()
    
    questions = conn.execute('''
        SELECT * FROM chatbot_questions WHERE chatbot_interview_id = ?
        ORDER BY question_number
    ''', (session['chatbot_interview_id'],)).fetchall()
    conn.close()
    
    return render_template('chatbot_report.html',
                         score=interview['total_score'],
                         feedback=interview['feedback'],
                         questions=questions)

@app.route('/view_chatbot_report/<int:interview_id>')
def view_chatbot_report(interview_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    interview = conn.execute('''
        SELECT * FROM chatbot_interviews WHERE id = ? AND user_id = ?
    ''', (interview_id, session['user_id'])).fetchone()
    
    if not interview:
        conn.close()
        return redirect(url_for('history'))
    
    questions = conn.execute('''
        SELECT * FROM chatbot_questions WHERE chatbot_interview_id = ?
        ORDER BY question_number
    ''', (interview_id,)).fetchall()
    conn.close()
    
    return render_template('chatbot_report.html',
                         score=interview['total_score'],
                         feedback=interview['feedback'],
                         questions=questions)

@app.route('/history')
def history():
    if 'user_id' not in session or session['role'] != 'candidate':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    full_interviews = conn.execute('''
        SELECT id, position, role, interview_type, total_score, status, created_at, completed_at
        FROM interviews
        WHERE user_id = ? AND interview_type = 'full'
        ORDER BY created_at DESC
    ''', (session['user_id'],)).fetchall()
    
    chatbot_interviews = conn.execute('''
        SELECT id, total_score, created_at
        FROM chatbot_interviews
        WHERE user_id = ?
        ORDER BY created_at DESC
    ''', (session['user_id'],)).fetchall()
    
    conn.close()
    
    return render_template('history.html', 
                         name=session['name'],
                         full_interviews=full_interviews,
                         chatbot_interviews=chatbot_interviews)

@app.route('/view_interview_report/<int:interview_id>')
def view_interview_report(interview_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    interview = conn.execute('''
        SELECT * FROM interviews WHERE id = ? AND user_id = ?
    ''', (interview_id, session['user_id'])).fetchone()
    
    if not interview:
        conn.close()
        return redirect(url_for('history'))
    
    questions = conn.execute('''
        SELECT q.question_text, r.answer_text, r.answer_score, r.feedback
        FROM questions q
        LEFT JOIN responses r ON q.id = r.question_id
        WHERE q.interview_id = ?
        ORDER BY q.question_number
    ''', (interview_id,)).fetchall()
    conn.close()
    
    question_answers = []
    for q in questions:
        question_answers.append({
            'question': q['question_text'],
            'answer': q['answer_text'] or 'Audio/Video answer',
            'score': q['answer_score'] or 0,
            'feedback': q['feedback'] or 'No feedback'
        })
    
    strengths = interview['strengths'].split('.') if interview['strengths'] else []
    weaknesses = interview['weaknesses'].split('.') if interview['weaknesses'] else []
    
    return render_template('report.html',
                         interview_id=interview['id'],
                         position=interview['position'],
                         date=interview['created_at'],
                         total_score=interview['total_score'],
                         questions_answered=len(questions),
                         interview_mode=interview['answer_mode'],
                         strengths=[s.strip() for s in strengths if s.strip()],
                         weaknesses=[w.strip() for w in weaknesses if w.strip()],
                         summary=interview['summary'],
                         question_answers=question_answers)

@app.route('/hr_view_report/<int:interview_id>')
def hr_view_report(interview_id):
    if 'user_id' not in session or session['role'] != 'hr':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    interview = conn.execute('SELECT * FROM interviews WHERE id = ?', (interview_id,)).fetchone()
    
    if not interview:
        conn.close()
        return redirect(url_for('hr_dashboard'))
    
    questions = conn.execute('''
        SELECT q.question_text, r.answer_text, r.answer_score, r.feedback
        FROM questions q
        LEFT JOIN responses r ON q.id = r.question_id
        WHERE q.interview_id = ?
        ORDER BY q.question_number
    ''', (interview_id,)).fetchall()
    conn.close()
    
    question_answers = []
    for q in questions:
        question_answers.append({
            'question': q['question_text'],
            'answer': q['answer_text'] or 'Audio/Video answer',
            'score': q['answer_score'] or 0,
            'feedback': q['feedback'] or 'No feedback'
        })
    
    strengths = interview['strengths'].split('.') if interview['strengths'] else []
    weaknesses = interview['weaknesses'].split('.') if interview['weaknesses'] else []
    
    return render_template('report.html',
                         interview_id=interview['id'],
                         position=interview['position'],
                         date=interview['created_at'],
                         total_score=interview['total_score'],
                         questions_answered=len(questions),
                         interview_mode=interview['answer_mode'],
                         strengths=[s.strip() for s in strengths if s.strip()],
                         weaknesses=[w.strip() for w in weaknesses if w.strip()],
                         summary=interview['summary'],
                         question_answers=question_answers,
                         is_hr=True)

@app.route('/view_candidate/<int:candidate_id>')
def view_candidate(candidate_id):
    if 'user_id' not in session or session['role'] != 'hr':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    candidate = conn.execute('''
        SELECT * FROM users WHERE id = ? AND role = 'candidate'
    ''', (candidate_id,)).fetchone()
    
    if not candidate:
        conn.close()
        return redirect(url_for('hr_dashboard'))
    
    full_interviews = conn.execute('''
        SELECT id, position, role, interview_type, answer_mode, total_score, status, created_at, completed_at
        FROM interviews
        WHERE user_id = ? AND interview_type = 'full'
        ORDER BY created_at DESC
    ''', (candidate_id,)).fetchall()
    
    chatbot_interviews = conn.execute('''
        SELECT id, total_score, created_at
        FROM chatbot_interviews
        WHERE user_id = ?
        ORDER BY created_at DESC
    ''', (candidate_id,)).fetchall()
    
    conn.close()
    
    return render_template('view_candidate.html',
                         candidate=candidate,
                         full_interviews=full_interviews,
                         chatbot_interviews=chatbot_interviews)

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session or session['role'] != 'candidate':
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        name = request.form['name']
        phone = request.form.get('phone', '')
        skills = request.form.get('skills', '')
        
        conn = get_db_connection()
        conn.execute('''
            UPDATE users 
            SET name = ?, phone = ?, skills = ?
            WHERE id = ?
        ''', (name, phone, skills, session['user_id']))
        conn.commit()
        conn.close()
        
        session['name'] = name
        
        return redirect(url_for('candidate_dashboard'))
    
    conn = get_db_connection()
    user = conn.execute('SELECT * FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    conn.close()
    
    return render_template('profile.html', user=user)

@app.route('/download_report/<int:interview_id>')
def download_report(interview_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    
    # Check if the user has access to this interview
    if session['role'] == 'candidate':
        interview = conn.execute('''
            SELECT * FROM interviews WHERE id = ? AND user_id = ?
        ''', (interview_id, session['user_id'])).fetchone()
    else:  # HR can view any interview
        interview = conn.execute('''
            SELECT * FROM interviews WHERE id = ?
        ''', (interview_id,)).fetchone()
    
    if not interview:
        conn.close()
        return "Interview not found", 404
    
    # Get questions and responses
    questions = conn.execute('''
        SELECT q.question_text, r.answer_text, r.answer_score, r.feedback
        FROM questions q
        LEFT JOIN responses r ON q.id = r.question_id
        WHERE q.interview_id = ?
        ORDER BY q.question_number
    ''', (interview_id,)).fetchall()
    
    conn.close()
    
    # Generate PDF
    from io import BytesIO
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    story = []
    
    # Title
    title_style = styles['Heading1']
    title_style.alignment = 1  # Center alignment
    story.append(Paragraph("Interview Report", title_style))
    story.append(Spacer(1, 0.5*inch))
    
    # Interview details
    story.append(Paragraph(f"Position: {interview['position']}", styles['Heading3']))
    story.append(Paragraph(f"Role: {interview['role']}", styles['Normal']))
    story.append(Paragraph(f"Date: {interview['created_at']}", styles['Normal']))
    story.append(Paragraph(f"Total Score: {interview['total_score']}/100", styles['Normal']))
    story.append(Paragraph(f"Questions Answered: {len(questions)}", styles['Normal']))
    story.append(Paragraph(f"Interview Mode: {interview['answer_mode']}", styles['Normal']))
    story.append(Spacer(1, 0.5*inch))
    
    # Questions and answers
    story.append(Paragraph("Questions and Answers", styles['Heading2']))
    story.append(Spacer(1, 0.2*inch))
    
    for i, q in enumerate(questions, 1):
        story.append(Paragraph(f"Question {i}: {q['question_text']}", styles['Heading4']))
        answer_text = q['answer_text'] or 'Audio/Video answer'
        story.append(Paragraph(f"Answer: {answer_text}", styles['Normal']))
        story.append(Paragraph(f"Score: {q['answer_score'] or 0}/10", styles['Normal']))
        feedback = q['feedback'] or 'No feedback'
        story.append(Paragraph(f"Feedback: {feedback}", styles['Normal']))
        story.append(Spacer(1, 0.3*inch))
    
    # Summary
    if interview['summary']:
        story.append(Paragraph("Summary", styles['Heading2']))
        story.append(Paragraph(interview['summary'], styles['Normal']))
        story.append(Spacer(1, 0.3*inch))
    
    # Strengths and Weaknesses
    if interview['strengths']:
        story.append(Paragraph("Strengths", styles['Heading2']))
        strengths = interview['strengths'].split('.')
        for strength in strengths:
            if strength.strip():
                story.append(Paragraph(f"• {strength.strip()}", styles['Normal']))
        story.append(Spacer(1, 0.3*inch))
    
    if interview['weaknesses']:
        story.append(Paragraph("Areas for Improvement", styles['Heading2']))
        weaknesses = interview['weaknesses'].split('.')
        for weakness in weaknesses:
            if weakness.strip():
                story.append(Paragraph(f"• {weakness.strip()}", styles['Normal']))
    
    doc.build(story)
    
    # Prepare the file for download
    buffer.seek(0)
    filename = f"interview_report_{interview['position']}_{interview['created_at'][:10]}.pdf"
    
    return send_file(
        buffer,
        as_attachment=True,
        download_name=filename,
        mimetype='application/pdf'
    )

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True)