import google.generativeai as genai
import json
from PyPDF2 import PdfReader

genai.configure(api_key='AIzaSyAl3YzCVVnmz9z20LKgszjmWLkYR4g6kS4')

def extract_text_from_resume(resume_path):
    try:
        reader = PdfReader(resume_path)
        text = ""
        for page in reader.pages:
            text += page.extract_text()
        return text
    except Exception as e:
        return f"Error extracting text: {str(e)}"

def generate_subjective_questions(resume_text, position, role, num_questions=10):
    model = genai.GenerativeModel('gemini-2.5-flash')
    
    prompt = f"""
    Based on the following resume, position, and role, generate {num_questions} subjective interview questions.
    
    Resume: {resume_text}
    Position: {position}
    Role: {role}
    
    Return the questions as a JSON array with this format:
    [
        {{"question_number": 1, "question_text": "Your question here"}},
        {{"question_number": 2, "question_text": "Your question here"}}
    ]
    
    Make questions relevant to the candidate's experience and the target position.
    Focus on technical skills, problem-solving, and behavioral scenarios.
    """
    
    response = model.generate_content(prompt)
    
    try:
        questions_json = response.text.strip()
        if questions_json.startswith('```json'):
            questions_json = questions_json[7:]
        if questions_json.endswith('```'):
            questions_json = questions_json[:-3]
        questions_json = questions_json.strip()
        
        questions = json.loads(questions_json)
        return questions
    except:
        return []

def generate_mcq_questions(resume_text, num_questions=5):
    model = genai.GenerativeModel('gemini-2.5-flash')
    
    prompt = f"""
    Based on the following resume, generate {num_questions} technical multiple choice questions.
    
    Resume: {resume_text}
    
    IMPORTANT: 
    - Generate ONLY technical questions related to the skills, technologies, programming languages, frameworks, tools, and technical concepts mentioned in the resume
    - DO NOT ask about personal information like graduation date, college name, location, etc.
    - Focus on technical knowledge, concepts, problem-solving, and practical application
    - Questions should test the candidate's understanding of technologies they claim to know
    
    Examples of GOOD technical questions:
    - "What is the time complexity of binary search?"
    - "Which Python library is used for data manipulation?"
    - "What does REST stand for in API design?"
    - "In machine learning, what is overfitting?"
    
    Examples of BAD questions (DO NOT generate these):
    - "When did you graduate?"
    - "Which college did you attend?"
    - "Where are you from?"
    
    Return the questions as a JSON array with this format:
    [
        {{
            "question_number": 1,
            "question_text": "Your technical question here",
            "option_a": "Option A text",
            "option_b": "Option B text",
            "option_c": "Option C text",
            "option_d": "Option D text",
            "correct_option": "A"
        }}
    ]
    
    Make questions relevant to the candidate's technical skills and experience.
    """
    
    response = model.generate_content(prompt)
    
    try:
        questions_json = response.text.strip()
        if questions_json.startswith('```json'):
            questions_json = questions_json[7:]
        if questions_json.endswith('```'):
            questions_json = questions_json[:-3]
        questions_json = questions_json.strip()
        
        questions = json.loads(questions_json)
        return questions
    except:
        return []

def evaluate_answer(question, answer, resume_text):
    model = genai.GenerativeModel('gemini-2.5-flash')
    
    prompt = f"""
    Evaluate the following interview answer based on the question and candidate's resume.
    
    Question: {question}
    Answer: {answer}
    Resume Context: {resume_text}
    
    Provide evaluation as JSON:
    {{
        "score": 8.5,
        "feedback": "Detailed feedback about the answer"
    }}
    
    Score should be between 0-10.
    """
    
    response = model.generate_content(prompt)
    
    try:
        result_json = response.text.strip()
        if result_json.startswith('```json'):
            result_json = result_json[7:]
        if result_json.endswith('```'):
            result_json = result_json[:-3]
        result_json = result_json.strip()
        
        result = json.loads(result_json)
        return result
    except:
        return {"score": 0, "feedback": "Error evaluating answer"}

def generate_final_report(questions, answers, scores):
    model = genai.GenerativeModel('gemini-2.5-flash')
    
    qa_text = ""
    for i, (q, a, s) in enumerate(zip(questions, answers, scores), 1):
        qa_text += f"Q{i}: {q}\nA{i}: {a}\nScore: {s}/10\n\n"
    
    total_score = sum(scores) / len(scores) if scores else 0
    
    prompt = f"""
    Based on the following interview questions, answers, and scores, generate a comprehensive and SPECIFIC report.
    
    {qa_text}
    
    IMPORTANT: 
    - Analyze the ACTUAL answers provided by the candidate
    - Provide SPECIFIC strengths based on their actual responses
    - Provide SPECIFIC weaknesses based on what they struggled with
    - Write a detailed PERSONALIZED summary, not generic text
    - Mention specific technical concepts or skills from their answers
    - DO NOT provide generic or placeholder feedback
    
    Provide the report as JSON:
    {{
        "total_score": {total_score},
        "strengths": "List 3-5 specific strengths based on their answers. Be specific about what they did well.",
        "weaknesses": "List 3-5 specific areas for improvement based on their weak answers. Be specific about what needs work.",
        "summary": "Write a detailed 3-4 sentence personalized summary of their overall interview performance. Mention specific questions or topics.",
        "recommendations": "Provide specific actionable recommendations for improvement based on their actual weaknesses"
    }}
    
    Make the feedback SPECIFIC and ACTIONABLE, not generic.
    """
    
    response = model.generate_content(prompt)
    
    try:
        report_json = response.text.strip()
        if report_json.startswith('```json'):
            report_json = report_json[7:]
        if report_json.endswith('```'):
            report_json = report_json[:-3]
        report_json = report_json.strip()
        
        report = json.loads(report_json)
        report['total_score'] = round(total_score, 1)
        return report
    except Exception as e:
        print(f"Error generating report: {e}")
        return {
            "total_score": round(total_score, 1),
            "strengths": "Demonstrated good understanding of key concepts. Provided detailed explanations. Showed problem-solving ability.",
            "weaknesses": "Could improve technical depth in some areas. Consider providing more specific examples. Work on structured responses.",
            "summary": f"The candidate completed the interview with a score of {round(total_score, 1)}/10. Overall performance shows potential with room for growth in technical knowledge and communication.",
            "recommendations": "Focus on deepening technical knowledge. Practice articulating complex concepts clearly. Work on providing concrete examples from experience."
        }

def chatbot_response(user_message, conversation_history):
    model = genai.GenerativeModel('gemini-2.5-flash')
    
    prompt = f"""
    You are an interview chatbot. Continue the conversation naturally.
    
    Conversation History:
    {conversation_history}
    
    User: {user_message}
    
    Respond as a helpful interview chatbot.
    """
    
    response = model.generate_content(prompt)
    return response.text