from dotenv import load_dotenv
import os

load_dotenv()

BOT_TOKEN = os.environ.get('BOT_TOKEN')
SQLALCHEMY_DATABASE_URI = os.environ.get('SQLALCHEMY_DATABASE_URI')

RECAPTCHA_PUBLIC_KEY = os.environ.get('RECAPTCHA_PUBLIC_KEY')
RECAPTCHA_PRIVATE_KEY = os.environ.get('RECAPTCHA_PRIVATE_KEY')

SMTP_HOST = os.environ.get('SMTP_HOST')
SMTP_USER = os.environ.get('SMTP_USER')
SMTP_PASSWORD = os.environ.get('SMTP_PASSWORD')

TELEGRAM_LINK = os.environ.get('TELEGRAM_LINK')

AVAILABLE_LANGUAGES = ['en', 'ru']
AVAILABLE_DOMAINS = [
    'go1.ink',
    'cctl.ink',
    'lowflow.link'
]

REGISTERED_LIMIT = 100
UNREGISTERED_LIMIT = 5
