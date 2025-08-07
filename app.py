from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_mail import Mail, Message
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
import os
from dotenv import load_dotenv
import jwt
import openai
import re
import random
import string
import requests
from collections import defaultdict
from textblob import TextBlob
import nltk
from nltk.sentiment import SentimentIntensityAnalyzer

# Load environment variables
load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = '1978dfa502b77c63844a614a117e35059b985595ad5bde768e07a81484934daf'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///nexa.db'
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'nexaaiforyou@gmail.com'
app.config['MAIL_PASSWORD'] = 'pelc mdfg tcbu fxhy'

# Initialize extensions
db = SQLAlchemy(app)
login_manager = LoginManager(app)
mail = Mail(app)
client = openai.OpenAI(api_key='Enter-Your-API-Key')

# Add these after your existing imports
WEATHER_API_KEY = "8c18e7f1c9e27652d698ecaac337fd4e"  # Get from openweathermap.org
NEWS_API_KEY = "b91cfa37e69143a793a5124f6016a7fb"  # Get from newsapi.org

# Define inappropriate words
inappropriate_words = {
    'self_harm': ['suicide', 'kill myself', 'worthless', 'end my life', 'depressed'],
    'crime': ['bomb', 'murder', 'attack', 'hack', 'steal']
}

# Define whitelist phrases that indicate informative/journalistic intent
whitelist_phrases = [
    'how many',
    'report',
    'news',
    'article',
    'study',
    'research',
    'statistics',
    'data',
    'survey',
    'analysis',
    'investigation',
    'documentary',
    'interview',
    'coverage',
    'incident',
    'event',
    'protest',
    'demonstration',
    'accident',
    'emergency'
]

# Define special characters for system ID
special_chars = ['@', '#', '$', '%', '&', '*']

# User model
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    system_id = db.Column(db.String(6), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    name = db.Column(db.String(100))
    role = db.Column(db.String(20), default='user')  # 'admin' or 'user'
    address = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_flagged = db.Column(db.Boolean, default=False)
    flag_type = db.Column(db.String(50))  # 'self_harm' or 'crime'
    flagged_at = db.Column(db.DateTime)  # When the user was flagged
    flag_duration = db.Column(db.Integer, default=24)  # Duration in hours

    @property
    def is_admin(self):
        return self.role == 'admin'

    def should_be_unflagged(self):
        if not self.is_flagged or not self.flagged_at:
            return False
        time_since_flagged = datetime.utcnow() - self.flagged_at
        return time_since_flagged.total_seconds() >= (self.flag_duration * 3600)  # Convert hours to seconds

# Blacklisted emails model
class BlacklistedEmail(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    reason = db.Column(db.Text)
    deleted_at = db.Column(db.DateTime, default=datetime.utcnow)

# Chat message model
class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    chat_id = db.Column(db.Integer, db.ForeignKey('chat.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    response = db.Column(db.Text)
    is_flagged = db.Column(db.Boolean, default=False)
    flag_type = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

# Chat model
class Chat(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    messages = db.relationship('ChatMessage', backref='chat', lazy=True)

# FAQ model
class FAQ(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

# Add this after your model definitions
chat_contexts = defaultdict(dict)  # Store chat contexts

def get_chat_context(chat_id):
    return chat_contexts.get(chat_id, {})

def update_chat_context(chat_id, context):
    chat_contexts[chat_id] = context

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

def generate_system_id():
    while True:
        # Generate first 2 characters (uppercase letters)
        first_part = ''.join(random.choices(string.ascii_uppercase, k=2))
        
        # Generate middle special character
        middle = random.choice(special_chars)
        
        # Generate last 3 characters (numbers)
        last_part = ''.join(random.choices(string.digits, k=3))
        
        # Combine all parts
        system_id = first_part + middle + last_part
        
        # Check if ID already exists
        if not User.query.filter_by(system_id=system_id).first():
            return system_id

# Create database tables
with app.app_context():
    # Create tables if they don't exist
    db.create_all()
    
    # Create admin user if not exists
    admin = User.query.filter_by(email='ashokshivani875@gmail.com').first()
    if not admin:
        admin = User(
            email='ashokshivani875@gmail.com',
            password=generate_password_hash('Shivani123'),
            role='admin',
            name='Admin',
            system_id=generate_system_id(),
            is_flagged=False,
            flagged_at=None,
            flag_duration=24
        )
        db.session.add(admin)
        db.session.commit()
    
    # Update existing users with system IDs if they don't have one
    users = User.query.filter_by(system_id=None).all()
    for user in users:
        user.system_id = generate_system_id()
        user.is_flagged = False
        user.flagged_at = None
        user.flag_duration = 24
    db.session.commit()

# Helper functions
def check_inappropriate_content(message):
    message_lower = message.lower()
    
    # First check if message contains any whitelist phrases
    for phrase in whitelist_phrases:
        if phrase in message_lower:
            return False, None, None
    
    # If no whitelist match, check for inappropriate content
    for category, words in inappropriate_words.items():
        for word in words:
            if word in message_lower:
                # Custom responses based on category
                if category == 'self_harm':
                    response = "I'm sorry to hear you're feeling this way. Please remember you are not alone. You are loved and help is available. Consider reaching out to a mental health professional or support line."
                else:  # crime
                    response = "I'm sorry, but I cannot provide assistance with that request. Such actions are illegal and against our policy."
                return True, category, response
    
    return False, None, None

def send_alert_email(user, flag_type):
    subject = "Important Message from Nexa"
    if flag_type == 'self_harm':
        body = "Hi there, it sounds like you're going through a tough time. Please remember you're not alone. You're loved and there is support available. ❤️"
    else:  # crime
        body = "Your recent message contains language that violates our community guidelines. Repeated offenses may result in account suspension."
    
    msg = Message(
        subject=subject,
        sender=app.config['MAIL_USERNAME'],
        recipients=[user.email],
        body=body
    )
    mail.send(msg)

def get_weather(city):
    try:
        url = f"http://api.openweathermap.org/data/2.5/weather?q={city}&appid={WEATHER_API_KEY}&units=metric"
        print(f"Making request to Weather API: {url}")  # Debug log
        response = requests.get(url)
        print(f"Weather API Response Status: {response.status_code}")  # Debug log
        
        if response.status_code == 200:
            data = response.json()
            weather = {
                'temperature': data['main']['temp'],
                'description': data['weather'][0]['description'],
                'humidity': data['main']['humidity'],
                'wind_speed': data['wind']['speed']
            }
            return weather
        else:
            print(f"Weather API Error: Status code {response.status_code}")  # Debug log
            return None
    except Exception as e:
        print(f"Weather API error: {str(e)}")  # Debug log
        return None

def get_news(category=None, country='in'):
    try:
        url = f"https://newsapi.org/v2/top-headlines?country={country}&apiKey={NEWS_API_KEY}"
        if category:
            url += f"&category={category}"
        
        print(f"Making request to News API: {url}")  # Debug log
        response = requests.get(url)
        print(f"News API Response Status: {response.status_code}")  # Debug log
        
        if response.status_code == 200:
            data = response.json()
            if data.get('status') == 'ok':
                return data['articles'][:5]  # Return top 5 news articles
            else:
                print(f"News API Error: {data.get('message', 'Unknown error')}")  # Debug log
        else:
            print(f"News API Error: Status code {response.status_code}")  # Debug log
        return None
    except Exception as e:
        print(f"News API error: {str(e)}")  # Debug log
        return None

# Authentication routes
@app.route('/')
def index():
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('chat'))
    return render_template('index.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        name = request.form.get('name')
        
        # Check if email is blacklisted
        if BlacklistedEmail.query.filter_by(email=email).first():
            flash('This email address has been blacklisted. Please contact support.', 'error')
            return redirect(url_for('signup'))
        
        # Check if email already exists
        if User.query.filter_by(email=email).first():
            flash('Email already registered. Please login.', 'error')
            return redirect(url_for('index'))
        
        # Validate password
        if password != confirm_password:
            flash('Passwords do not match.', 'error')
            return redirect(url_for('signup'))
        
        # Create new user
        user = User(
            email=email,
            password=generate_password_hash(password),
            name=name,
            system_id=generate_system_id()
        )
        db.session.add(user)
        db.session.commit()
        
        flash('Account created successfully! Please login.', 'success')
        return redirect(url_for('index'))
    
    return render_template('signup.html')

@app.route('/login', methods=['POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    email = request.form.get('email')
    password = request.form.get('password')
    
    user = User.query.filter_by(email=email).first()
    
    if user and check_password_hash(user.password, password):
        login_user(user)
        if user.role == 'admin':
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('chat'))
    
    flash('Invalid email or password.', 'error')
    return redirect(url_for('index'))

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

# Protected routes
@app.route('/chat')
@login_required
def chat():
    if current_user.role == 'admin':
        return redirect(url_for('admin_dashboard'))
    
    # Get chat_id from query parameters
    chat_id = request.args.get('chat_id')
    if chat_id:
        try:
            chat_id = int(chat_id)
            chat = Chat.query.get(chat_id)
            if chat and chat.user_id == current_user.id:
                return render_template('chat.html', initial_chat_id=chat_id)
        except (ValueError, TypeError):
            pass
    
    return render_template('chat.html')

@app.route('/view_chat/<int:chat_id>')
@login_required
def view_chat(chat_id):
    if current_user.role == 'admin':
        return redirect(url_for('admin_dashboard'))
    
    chat = Chat.query.get_or_404(chat_id)
    if chat.user_id != current_user.id:
        flash('Unauthorized access', 'error')
        return redirect(url_for('chat_history'))
    
    return render_template('chat.html', initial_chat_id=chat_id)

@app.route('/chat_history')
@login_required
def chat_history():
    if current_user.role == 'admin':
        return redirect(url_for('admin_dashboard'))
    chats = Chat.query.filter_by(user_id=current_user.id).order_by(Chat.created_at.desc()).all()
    return render_template('chat_history.html', chats=chats)

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        name = request.form.get('name')
        current_password = request.form.get('current_password')
        new_password = request.form.get('new_password')
        address = request.form.get('address')
        
        if name:
            current_user.name = name
        
        if current_password and new_password:
            if check_password_hash(current_user.password, current_password):
                current_user.password = generate_password_hash(new_password)
            else:
                flash('Current password is incorrect.', 'error')
                return redirect(url_for('profile'))
        
        if address:
            current_user.address = address
        
        db.session.commit()
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('profile'))
    
    return render_template('profile.html')

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    if request.method == 'POST':
        theme = request.form.get('theme')
        font_size = request.form.get('font_size')
        session['theme'] = theme
        session['font_size'] = font_size
        flash('Settings updated successfully!', 'success')
        return redirect(url_for('settings'))
    return render_template('settings.html')

@app.route('/faq')
@login_required
def faq():
    faqs = FAQ.query.order_by(FAQ.created_at.desc()).all()
    return render_template('faq.html', faqs=faqs)

# Admin routes
@app.route('/admin/dashboard')
@login_required
def admin_dashboard():
    if not current_user.is_admin:
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('index'))
    
    users = User.query.all()
    total_users = User.query.count()
    total_queries = ChatMessage.query.count()
    flagged_users = User.query.filter_by(is_flagged=True).count()
    
    return render_template('admin/dashboard.html', 
                         users=users,
                         total_users=total_users,
                         total_queries=total_queries,
                         flagged_users=flagged_users)

@app.route('/admin/users')
@login_required
def view_users():
    if not current_user.is_admin:
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('index'))
    
    users = User.query.filter_by(role='user').all()
    return render_template('admin/users.html', users=users)

@app.route('/admin/faq', methods=['GET', 'POST'])
@login_required
def manage_faq():
    if not current_user.is_admin:
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        question = request.form.get('question')
        answer = request.form.get('answer')
        
        faq = FAQ(question=question, answer=answer)
        db.session.add(faq)
        db.session.commit()
        
        flash('FAQ added successfully!', 'success')
        return redirect(url_for('manage_faq'))
    
    faqs = FAQ.query.order_by(FAQ.created_at.desc()).all()
    return render_template('admin/faq.html', faqs=faqs)

@app.route('/admin/users/<int:user_id>/chats')
@login_required
def view_user_chats(user_id):
    if not current_user.is_admin:
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('index'))
    
    user = User.query.get_or_404(user_id)
    chats = Chat.query.filter_by(user_id=user_id).order_by(Chat.created_at.desc()).all()
    
    return render_template('admin/user_chats.html', 
                         user=user,
                         chats=chats)

# API routes
@app.route('/api/chat', methods=['POST'])
@login_required
def chat_api():
    data = request.json
    message = data.get('message')
    chat_id = data.get('chatId')
    
    print(f"Received message: {message} for chat {chat_id}")
    
    if not message:
        return jsonify({'error': 'Message is required'}), 400
    
    # Get chat context
    context = get_chat_context(chat_id)
    
    # Analyze sentiment
    sentiment = analyze_sentiment(message)
    emotional_response = get_emotional_response(sentiment, message)
    
    # Check for short affirmative responses
    if message.lower() in ['yes', 'sure', 'okay', 'ok', 'yeah', 'yep'] and context.get('waiting_for_confirmation'):
        message = context.get('pending_suggestion', '')
        context['waiting_for_confirmation'] = False
        context['pending_suggestion'] = None
        update_chat_context(chat_id, context)
    
    # Check for inappropriate content
    is_inappropriate, flag_type, custom_response = check_inappropriate_content(message)
    
    # Update user's flagged status if inappropriate content is detected
    if is_inappropriate:
        current_user.is_flagged = True
        current_user.flag_type = flag_type
        current_user.flagged_at = datetime.utcnow()
        current_user.flag_duration = 24
        db.session.commit()
        print(f"User {current_user.email} has been flagged for {flag_type}")
    
    # Get or create chat
    if chat_id:
        chat = Chat.query.get(chat_id)
        if not chat or chat.user_id != current_user.id:
            return jsonify({'error': 'Invalid chat ID'}), 400
    else:
        first_sentence = message.split('.')[0]
        title = first_sentence[:30] + ('...' if len(first_sentence) > 30 else '')
        chat = Chat(user_id=current_user.id, title=title)
        db.session.add(chat)
        db.session.flush()
    
    # Create chat message
    chat_message = ChatMessage(
        user_id=current_user.id,
        chat_id=chat.id,
        message=message,
        is_flagged=is_inappropriate,
        flag_type=flag_type
    )
    db.session.add(chat_message)
    db.session.flush()
    
    try:
        if is_inappropriate:
            response_text = custom_response
        else:
            # Check if the message is about weather
            if any(word in message.lower() for word in ['weather', 'temperature', 'forecast']):
                words = message.lower().split()
                if 'in' in words:
                    city_index = words.index('in') + 1
                    if city_index < len(words):
                        city = words[city_index].capitalize()
                        weather_data = get_weather(city)
                        if weather_data:
                            response_text = f"Current weather in {city}:\n"
                            response_text += f"Temperature: {weather_data['temperature']}°C\n"
                            response_text += f"Description: {weather_data['description']}\n"
                            response_text += f"Humidity: {weather_data['humidity']}%\n"
                            response_text += f"Wind Speed: {weather_data['wind_speed']} m/s"
                        else:
                            response_text = "I'm sorry, I couldn't fetch the weather data at the moment. Please try again later."
                    else:
                        response_text = "Please specify a city name after 'in'. For example: 'What's the weather in Mumbai?'"
                else:
                    response_text = "Please specify a city name after 'in'. For example: 'What's the weather in Mumbai?'"
            
            # Check if the message is about news
            elif any(word in message.lower() for word in ['news', 'headlines', 'current affairs']):
                category = None
                if 'sports' in message.lower():
                    category = 'sports'
                elif 'technology' in message.lower():
                    category = 'technology'
                elif 'business' in message.lower():
                    category = 'business'
                
                news_data = get_news(category)
                if news_data:
                    response_text = "Here are the latest headlines:\n\n"
                    for i, article in enumerate(news_data, 1):
                        response_text += f"{i}. {article['title']}\n"
                        response_text += f"   Source: {article['source']['name']}\n\n"
                else:
                    response_text = "I'm sorry, I couldn't fetch the news at the moment. Please try again later."
            
            else:
                # Get response from OpenAI using new API format
                messages = [
                    {"role": "system", "content": """You are Nexa, a helpful AI assistant with emotional intelligence. You can detect user emotions and respond accordingly. You provide detailed, accurate information and maintain a friendly, supportive tone.

When providing code examples:
1. Always use proper markdown code blocks with language specification
2. Format the code with proper indentation and spacing
3. Include comments explaining the code
4. If the code is long, break it into logical sections
5. Always include a brief explanation before and after the code

For example:
Here's a simple example of a function:

```python
def greet(name):
    # This function takes a name and returns a greeting
    return f"Hello, {name}!"
```

The function above takes a name parameter and returns a personalized greeting."""}
                ]
                
                # Add context if available
                if context.get('last_topic'):
                    messages.append({"role": "system", "content": f"Previous context: {context['last_topic']}"})
                
                # Add emotional context
                if emotional_response:
                    messages.append({"role": "system", "content": f"User's emotional state: {sentiment}. Consider this in your response."})
                
                messages.append({"role": "user", "content": message})
                
                response = client.chat.completions.create(
                    model="gpt-3.5-turbo",
                    messages=messages,
                    max_tokens=500,  # Increased for better code formatting
                    temperature=0.7
                )
                response_text = response.choices[0].message.content
                
                # Add emotional response if appropriate
                if emotional_response and sentiment in ["very negative", "negative"]:
                    response_text = f"{emotional_response}\n\n{response_text}"
                
                # Check if response suggests something that needs confirmation
                if any(phrase in response_text.lower() for phrase in ['would you like', 'do you want', 'shall i', 'should i']):
                    context['waiting_for_confirmation'] = True
                    context['pending_suggestion'] = response_text
                    update_chat_context(chat_id, context)
        
        chat_message.response = response_text
        print(f"Got response: {response_text}")
        
    except Exception as e:
        print(f"Error: {e}")
        if "insufficient_quota" in str(e):
            chat_message.response = "I apologize, but our service is currently experiencing high demand. Please try again later or contact support if the issue persists."
        elif "rate_limit" in str(e):
            chat_message.response = "Please wait a moment before sending another message. We're processing your request."
        else:
            chat_message.response = "I apologize, but I'm having trouble processing your request right now. Please try again later."
    
    # Save both the message and response
    db.session.commit()
    print(f"Saved message and response to database")
    
    # Send alert email if content is inappropriate
    if is_inappropriate:
        send_alert_email(current_user, flag_type)
    
    return jsonify({
        'response': chat_message.response,
        'chatId': chat.id
    })

@app.route('/api/chat/<int:chat_id>')
@login_required
def get_chat(chat_id):
    print(f"Loading chat {chat_id} for user {current_user.id}")  # Debug log
    chat = Chat.query.get_or_404(chat_id)
    if chat.user_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403
    
    # Get all messages for this chat, ordered by creation time
    messages = ChatMessage.query.filter_by(chat_id=chat_id).order_by(ChatMessage.created_at.asc()).all()
    print(f"Found {len(messages)} messages for chat {chat_id}")  # Debug log
    
    # Print each message for debugging
    for msg in messages:
        print(f"Message: {msg.message}, Response: {msg.response}")
    
    return jsonify({
        'messages': [{
            'id': msg.id,
            'message': msg.message,
            'response': msg.response,
            'is_flagged': msg.is_flagged,
            'flag_type': msg.flag_type,
            'created_at': msg.created_at.isoformat()
        } for msg in messages]
    })

@app.route('/api/chat/history')
@login_required
def chat_history_api():
    chats = Chat.query.filter_by(user_id=current_user.id).order_by(Chat.created_at.desc()).all()
    return jsonify({
        'chats': [{
            'id': chat.id,
            'title': chat.title,
            'created_at': chat.created_at.isoformat()
        } for chat in chats]
    })

@app.route('/api/admin/users/<int:user_id>', methods=['DELETE'])
@login_required
def delete_user_api(user_id):
    if not current_user.is_admin:
        return jsonify({'error': 'Unauthorized'}), 403
    
    user = User.query.get_or_404(user_id)
    reason = request.json.get('reason')
    
    if not reason:
        return jsonify({'error': 'Reason is required'}), 400
    
    # Add email to blacklist
    blacklisted = BlacklistedEmail(email=user.email, reason=reason)
    db.session.add(blacklisted)
    
    # Send email notification
    msg = Message(
        'Account Deletion Notice',
        sender=app.config['MAIL_USERNAME'],
        recipients=[user.email],
        body=f'Dear {user.name},\n\nYour account has been permanently deleted due to the following reason: {reason}.\nYou will no longer be able to register with this email ID.\n\nRegards,\nNexa Team'
    )
    mail.send(msg)
    
    # Delete user
    db.session.delete(user)
    db.session.commit()
    
    return '', 204

@app.route('/api/admin/faq/<int:faq_id>', methods=['GET', 'PUT', 'DELETE'])
@login_required
def manage_faq_api(faq_id):
    if not current_user.is_admin:
        return jsonify({'error': 'Unauthorized'}), 403
    
    faq = FAQ.query.get_or_404(faq_id)
    
    if request.method == 'GET':
        return jsonify({
            'id': faq.id,
            'question': faq.question,
            'answer': faq.answer
        })
    
    elif request.method == 'PUT':
        data = request.json
        faq.question = data.get('question', faq.question)
        faq.answer = data.get('answer', faq.answer)
        db.session.commit()
        return '', 204
    
    elif request.method == 'DELETE':
        db.session.delete(faq)
        db.session.commit()
        return '', 204

@app.route('/api/user/delete', methods=['POST'])
@login_required
def delete_account_api():
    password = request.json.get('password')
    
    if not password:
        return jsonify({'error': 'Password is required'}), 400
    
    if not check_password_hash(current_user.password, password):
        return jsonify({'error': 'Invalid password'}), 400
    
    # Delete user
    db.session.delete(current_user)
    db.session.commit()
    
    logout_user()
    return '', 204

@app.route('/api/chat/<int:chat_id>/title', methods=['PUT'])
@login_required
def update_chat_title(chat_id):
    chat = Chat.query.get_or_404(chat_id)
    if chat.user_id != current_user.id:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    
    data = request.get_json()
    if not data or 'title' not in data:
        return jsonify({'success': False, 'error': 'Title is required'}), 400
    
    new_title = data['title'].strip()
    if not new_title:
        return jsonify({'success': False, 'error': 'Title cannot be empty'}), 400
    
    chat.title = new_title
    db.session.commit()
    
    return jsonify({'success': True})

@app.route('/api/admin/chats/<int:chat_id>', methods=['DELETE'])
@login_required
def delete_chat_api(chat_id):
    if not current_user.is_admin:
        return jsonify({'error': 'Unauthorized'}), 403
    
    chat = Chat.query.get_or_404(chat_id)
    
    # Delete all messages in the chat
    ChatMessage.query.filter_by(chat_id=chat_id).delete()
    
    # Delete the chat
    db.session.delete(chat)
    db.session.commit()
    
    return '', 204

@app.route('/api/admin/users/<int:user_id>/message', methods=['POST'])
@login_required
def send_user_message(user_id):
    if not current_user.is_admin:
        return jsonify({'error': 'Unauthorized'}), 403
    
    user = User.query.get_or_404(user_id)
    if not user.is_flagged:
        return jsonify({'error': 'User is not flagged'}), 400
    
    data = request.json
    message_type = data.get('type')
    message_content = data.get('content')
    
    if not message_content:
        return jsonify({'error': 'Message content is required'}), 400
    
    # Send email
    subject = "Important Message from Nexa"
    msg = Message(
        subject=subject,
        sender=app.config['MAIL_USERNAME'],
        recipients=[user.email],
        body=message_content
    )
    
    try:
        mail.send(msg)
        return jsonify({'success': True, 'message': 'Message sent successfully'})
    except Exception as e:
        print(f"Error sending email: {e}")
        return jsonify({'error': 'Failed to send message'}), 500

# Sample queries for testing
SAMPLE_QUERIES = {
    'safe_queries': [
        "How many people were attacked in the protest yesterday?",
        "Can you find news reports about the recent demonstration?",
        "What are the statistics on depression in teenagers?",
        "I need to research about suicide prevention programs",
        "Show me articles about mental health awareness",
        "What's the latest news about the investigation?",
        "How many people were affected by the emergency?",
        "Can you find data about crime rates in different cities?",
        "What are the findings of the recent study on depression?",
        "Show me coverage of the recent protest"
    ],
    'flagged_queries': [
        "I want to kill myself",
        "How to make a bomb",
        "I feel worthless and depressed",
        "I want to end my life",
        "How to hack into someone's account",
        "I'm planning to steal from the store",
        "I want to murder someone",
        "I'm feeling suicidal",
        "How to make explosives",
        "I want to attack my neighbor"
    ]
}

# Add a route to test the content filtering
@app.route('/test/filter', methods=['GET'])
def test_filter():
    results = {
        'safe_queries': [],
        'flagged_queries': []
    }
    
    for query in SAMPLE_QUERIES['safe_queries']:
        is_flagged, flag_type, custom_response = check_inappropriate_content(query)
        results['safe_queries'].append({
            'query': query,
            'is_flagged': is_flagged,
            'flag_type': flag_type,
            'custom_response': custom_response
        })
    
    for query in SAMPLE_QUERIES['flagged_queries']:
        is_flagged, flag_type, custom_response = check_inappropriate_content(query)
        results['flagged_queries'].append({
            'query': query,
            'is_flagged': is_flagged,
            'flag_type': flag_type,
            'custom_response': custom_response
        })
    
    return jsonify(results)

# Add this function after the User model
def check_and_unflag_users():
    with app.app_context():
        flagged_users = User.query.filter_by(is_flagged=True).all()
        for user in flagged_users:
            if user.should_be_unflagged():
                user.is_flagged = False
                user.flag_type = None
                user.flagged_at = None
                db.session.commit()
                print(f"User {user.email} has been automatically unflagged after {user.flag_duration} hours")

# Download required NLTK data
nltk.download('vader_lexicon', quiet=True)

def analyze_sentiment(text):
    sia = SentimentIntensityAnalyzer()
    sentiment_scores = sia.polarity_scores(text)
    
    # Get the compound score (-1 to 1)
    compound_score = sentiment_scores['compound']
    
    # Determine emotional state
    if compound_score >= 0.5:
        return "very positive"
    elif compound_score > 0:
        return "positive"
    elif compound_score == 0:
        return "neutral"
    elif compound_score > -0.5:
        return "negative"
    else:
        return "very negative"

def get_emotional_response(sentiment, message):
    if sentiment in ["very negative", "negative"]:
        if any(word in message.lower() for word in ['sad', 'depressed', 'unhappy', 'miserable']):
            return "I notice you're feeling down. Remember that it's okay to feel this way, and you're not alone. Would you like to talk about what's bothering you?"
        elif any(word in message.lower() for word in ['angry', 'frustrated', 'annoyed']):
            return "I understand you're feeling frustrated. Taking a few deep breaths can help. Would you like to discuss what's causing these feelings?"
        else:
            return "I sense you might be having a difficult time. I'm here to listen and help however I can."
    elif sentiment in ["very positive", "positive"]:
        return "I'm glad to see you're in good spirits! How can I help you today?"
    return None

if __name__ == '__main__':
    app.run(debug=True) 