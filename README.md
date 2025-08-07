# Nexa - Intelligent Chatbot Platform

Nexa is a full-stack chatbot platform built with Flask and SQLite, featuring role-based authentication, content moderation, and an intuitive user interface.

## Features

- **Role-based Authentication**
  - Admin and User roles
  - Secure login/signup system
  - Password hashing
  - Session management

- **User Features**
  - Chat with AI assistant
  - View chat history
  - Profile management
  - Theme customization (light/dark)
  - Font size settings
  - FAQ access

- **Admin Features**
  - User management dashboard
  - User statistics
  - Content moderation
  - FAQ management
  - User deletion with blacklisting

- **Security Features**
  - Content flagging system
  - Inappropriate content detection
  - Automated email alerts
  - Blacklist system for banned users

## Prerequisites

- Python 3.8+
- pip (Python package manager)
- Gmail account for email notifications

## Installation

1. Clone the repository:
   ```bash
   git clone <repository-url>
   cd nexa
   ```

2. Create a virtual environment:
   ```bash
   python -m venv venv
   ```

3. Activate the virtual environment:
   - Windows:
     ```bash
     venv\Scripts\activate
     ```
   - Unix/MacOS:
     ```bash
     source venv/bin/activate
     ```

4. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

5. Create a `.env` file in the root directory with the following content:
   ```
   OPENAI_API_KEY=your_openai_api_key
   MAIL_USERNAME=your_gmail_address
   MAIL_PASSWORD=your_gmail_app_password
   SECRET_KEY=your_secret_key
   ```

   Note: For Gmail, you'll need to generate an App Password. Follow these steps:
   1. Go to your Google Account settings
   2. Navigate to Security
   3. Enable 2-Step Verification if not already enabled
   4. Go to App Passwords
   5. Generate a new app password for "Mail"

## Running the Application

1. Initialize the database:
   ```bash
   flask db init
   flask db migrate
   flask db upgrade
   ```

2. Run the application:
   ```bash
   python app.py
   ```

3. Access the application at `http://localhost:5000`

## Default Admin Credentials

- Email: ashokshivani875@gmail.com
- Password: Shivani123

## Project Structure

```
nexa/
├── app.py              # Main application file
├── requirements.txt    # Python dependencies
├── .env               # Environment variables
├── templates/         # HTML templates
│   ├── base.html
│   ├── index.html
│   ├── chat.html
│   ├── profile.html
│   ├── settings.html
│   ├── faq.html
│   └── admin/
│       ├── dashboard.html
│       ├── users.html
│       └── faq.html
└── instance/         # SQLite database
    └── nexa.db
```

## Contributing

1. Fork the repository
2. Create a new branch
3. Make your changes
4. Submit a pull request

## License

This project is licensed under the MIT License - see the LICENSE file for details. 