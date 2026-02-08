import random
import smtplib
import string
from datetime import datetime, timedelta, UTC
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from flask import Flask, abort
from flask import request, redirect, render_template, session, flash
from flask_apscheduler import APScheduler
from flask_babel import Babel, _
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import FlaskForm, RecaptchaField
from sqlalchemy import or_
from sqlalchemy.orm import relationship
from werkzeug.security import generate_password_hash, check_password_hash
from wtforms import StringField, PasswordField
from wtforms.validators import InputRequired, Email, ValidationError

from config import *

app = Flask(__name__)

app.config['LANGUAGES'] = AVAILABLE_LANGUAGES
app.config['SQLALCHEMY_DATABASE_URI'] = SQLALCHEMY_DATABASE_URI
app.config['SECRET_KEY'] = 'secret'
app.config['CSRF_SESSION_KEY'] = 'secret'

app.config['RECAPTCHA_PUBLIC_KEY'] = RECAPTCHA_PUBLIC_KEY
app.config['RECAPTCHA_PRIVATE_KEY'] = RECAPTCHA_PRIVATE_KEY
app.config['RECAPTCHA_USE_SSL'] = False


def get_locale():
    return request.accept_languages.best_match(app.config['LANGUAGES'])


db = SQLAlchemy(app)
babel = Babel(app, locale_selector=get_locale)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

    telegram_id = db.Column(db.Integer, db.ForeignKey('telegram_user.id'), unique=True)
    telegram_user = relationship('TelegramUser', backref=db.backref('user', uselist=False))

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def created_links(self):
        return get_created_links(self.id, self.telegram_id)

    @property
    def links_amount(self):
        return len(self.created_links)


class TelegramUser(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    @property
    def user_id(self):
        return self.user.id if self.user else None

    @property
    def created_links(self):
        return get_created_links(self.user_id, self.id)

    @property
    def links_amount(self):
        return len(self.created_links)


class Link(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(UTC))
    short_url = db.Column(db.String(100), nullable=False)
    original_url = db.Column(db.String(500), nullable=False)
    short_url_domain = db.Column(db.String(100), nullable=False)
    short_url_hash = db.Column(db.String(100), unique=True, nullable=False)

    user_id = db.Column(db.Integer)
    telegram_id = db.Column(db.Integer)

    def id_matches(self, user_id, telegram_id):
        return ((self.user_id is not None and self.user_id == user_id) or
                (self.telegram_id is not None and self.telegram_id == telegram_id))


def is_unique_email(_, field):
    if User.query.filter_by(email=field.data).first():
        raise ValidationError('Пользователь с таким email уже существует!')


class RegisterForm(FlaskForm):
    email = StringField('Email:', id='email', validators=[InputRequired(), Email(), is_unique_email])
    recaptcha = RecaptchaField()


class LoginForm(FlaskForm):
    email = StringField('Email:', id='email', validators=[InputRequired(), Email()])
    password = PasswordField('Password:', id='password', validators=[InputRequired()])
    recaptcha = RecaptchaField()


class ResetPasswordForm(FlaskForm):
    email = StringField('Email:', id='email', validators=[InputRequired(), Email()])
    recaptcha = RecaptchaField()


def generate_random_password(length=12):
    return ''.join(random.choices(string.ascii_letters + string.digits + string.punctuation, k=length))


def generate_unique_short_url_hash(length=6):
    while True:
        short_url_hash = ''.join(random.choices(string.ascii_letters + string.digits, k=length))
        if not Link.query.filter_by(short_url_hash=short_url_hash).first():
            return short_url_hash


def get_created_links(user_id=None, telegram_id=None):
    conditions = []

    if user_id is not None:
        conditions.append(Link.user_id == user_id)

    if telegram_id is not None:
        conditions.append(Link.telegram_id == telegram_id)

    return Link.query.filter(or_(*conditions)).order_by(Link.created_at.desc()).all()


def create_telegram_user(telegram_id):
    telegram_user = TelegramUser(id=telegram_id)

    db.session.add(telegram_user)
    db.session.commit()

    return telegram_user


def send_email(email, subject, body):
    msg = MIMEMultipart()
    msg["From"] = SMTP_USER
    msg["To"] = email
    msg["Subject"] = subject

    msg.attach(MIMEText(body, "plain"))

    with smtplib.SMTP(SMTP_HOST) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(SMTP_USER, email, msg.as_string())


scheduler = APScheduler()
scheduler.init_app(app)
scheduler.start()


@scheduler.task('cron', id='delete_old_links', day='*', hour='*')
def delete_old_links():
    with app.app_context():
        thirty_days_ago = datetime.now(UTC) - timedelta(days=30)
        db.session.query(Link) \
            .filter(Link.user_id.is_(None), Link.created_at < thirty_days_ago) \
            .delete(synchronize_session=False)

        db.session.commit()


@app.route('/register', methods=['GET', 'POST'])
def register():
    form = RegisterForm()

    if form.validate_on_submit():
        email = form.email.data
        password = generate_random_password()

        user = User(email=email)
        user.set_password(password)

        db.session.add(user)
        db.session.commit()

        send_email(email, _('Ваш новый пароль'), _('Ваш новый пароль: {password}').format(password=password))

        flash(_('Пароль от вашего аккаунта был отправлен на {email}!').format(email=email))
        return redirect('/login')

    for errors in form.errors.values():
        for error in errors:
            flash(error)

    return render_template('register.html', form=form)


@app.route('/login', methods=['GET', 'POST'])
def login():
    form = LoginForm()

    if form.validate_on_submit():
        email = form.email.data
        password = form.password.data

        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            session['user_id'] = user.id
            return redirect('/')

        else:
            flash(_('Неверные данные для входа!'))

    for errors in form.errors.values():
        for error in errors:
            flash(error)

    return render_template('login.html', form=form)


@app.route('/reset_password', methods=['GET', 'POST'])
def reset_password():
    form = ResetPasswordForm()

    if form.validate_on_submit():
        email = form.email.data
        password = generate_random_password()

        user = User.query.filter_by(email=email).first()
        if user:
            user.set_password(password)
            db.session.commit()

            send_email(email, _('Ваш новый пароль'), _('Ваш новый пароль: {password}').format(password=password))

            flash(_('Пароль от вашего аккаунта был отправлен на {email}!').format(email=email))
            return redirect('/login')

        else:
            flash(_('Пользователя с таким email не существует!'))

    for errors in form.errors.values():
        for error in errors:
            flash(error)

    return render_template('reset_password.html', form=form)


@app.route('/logout')
def logout():
    session.pop('user_id')
    return redirect('/')


@app.route('/', methods=['GET'])
def index():
    session.setdefault('links_amount', 0)

    user = db.session.get(User, session.get('user_id'))
    return render_template('index.html',
                           user=user,
                           links_limit=REGISTERED_LIMIT if user else UNREGISTERED_LIMIT,
                           links_amount=user.links_amount if user else session['links_amount'],
                           created_links=user.created_links if user else None,
                           available_domains=AVAILABLE_DOMAINS)


@app.route('/shorten', methods=['POST'])
def shorten():
    session.setdefault('links_amount', 0)

    user_id = session.get('user_id')
    original_url = request.form['url']
    short_url_domain = request.form['domain']

    if short_url_domain not in AVAILABLE_DOMAINS:
        abort(400)

    user = db.session.get(User, user_id)
    if user:
        if user.links_amount >= REGISTERED_LIMIT:
            flash(_('Превышен лимит созданных ссылок! Удали старые, чтобы создать ещё!'))
            return redirect('/')
    else:
        if session['links_amount'] >= UNREGISTERED_LIMIT:
            flash(_('Превышен лимит созданных ссылок! Войди в аккаунт, чтобы увеличить лимит!'))
            return redirect('/')

        session['links_amount'] += 1

    short_url_hash = generate_unique_short_url_hash()
    short_url = f'http://{short_url_domain}/{short_url_hash}'

    link = Link(
        short_url=short_url,
        original_url=original_url,
        short_url_domain=short_url_domain,
        short_url_hash=short_url_hash,
        user_id=user_id,
        telegram_id=user.telegram_id if user else None
    )

    db.session.add(link)
    db.session.commit()

    flash(_('Ссылка успешно сокращена!\n<a href="{short_url}">{short_url}</a>').format(short_url=short_url))
    return redirect('/')


@app.route('/delete', methods=['POST'])
def delete_link():
    user_id = session.get('user_id')
    link_id = request.form['link_id']

    user = db.session.get(User, user_id)
    if not user:
        abort(403)

    link = db.session.get(Link, link_id)
    if not link:
        abort(404)

    if link.id_matches(user.id, user.telegram_id):
        db.session.delete(link)
        db.session.commit()

        flash(_('Ссылка успешно удалена!'))
        return redirect('/')
    else:
        abort(403)


@app.route('/link_telegram')
def link_telegram():
    return redirect(TELEGRAM_LINK)


@app.route('/unlink_telegram')
def unlink_telegram():
    user_id = session.get('user_id')

    user = db.session.get(User, user_id)
    if not user:
        abort(403)

    user.telegram_user = None
    db.session.commit()

    flash(_('Telegram успешно отвязан!'))
    return redirect('/')


@app.route('/api/telegram/shorten', methods=['POST'])
def telegram_shorten():
    telegram_id = request.form['telegram_id']
    original_url = request.form['original_url']
    short_url_domain = request.form['short_url_domain']

    if short_url_domain not in AVAILABLE_DOMAINS:
        abort(400)

    telegram_user = db.session.get(TelegramUser, telegram_id)
    if not telegram_user:
        telegram_user = create_telegram_user(telegram_id)

    if (telegram_user.user and telegram_user.links_amount >= REGISTERED_LIMIT) or \
            (not telegram_user.user and telegram_user.links_amount >= UNREGISTERED_LIMIT):
        abort(429)

    short_url_hash = generate_unique_short_url_hash()
    short_url = f'http://{short_url_domain}/{short_url_hash}'

    link = Link(
        short_url=short_url,
        original_url=original_url,
        short_url_domain=short_url_domain,
        short_url_hash=short_url_hash,
        user_id=telegram_user.user_id,
        telegram_id=telegram_user.id
    )

    db.session.add(link)
    db.session.commit()

    return {'short_url': short_url}


@app.route('/api/telegram/account', methods=['POST'])
def telegram_account():
    telegram_id = request.form['telegram_id']

    telegram_user = db.session.get(TelegramUser, telegram_id)
    if not telegram_user:
        telegram_user = create_telegram_user(telegram_id)

    return {
        'email': telegram_user.user.email if telegram_user.user else None,
        'links_limit': REGISTERED_LIMIT if telegram_user.user else UNREGISTERED_LIMIT,
        'links_amount': telegram_user.links_amount,
        'created_links': [
            {
                'id': link.id,
                'short_url_domain': link.short_url_domain,
                'short_url_hash': link.short_url_hash,
                'short_url': link.short_url,
                'original_url': link.original_url,
                'created_at': link.created_at.strftime("%d.%m.%Y %H:%M")
            } for link in telegram_user.created_links
        ]
    }


@app.route('/api/telegram/login', methods=['POST'])
def telegram_login():
    telegram_id = request.form['telegram_id']
    email = request.form['email']
    password = request.form['password']

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(password):
        abort(400)

    telegram_user = db.session.get(TelegramUser, telegram_id)
    if not telegram_user:
        telegram_user = create_telegram_user(telegram_id)

    if telegram_user.user:
        abort(409)

    user.telegram_user = telegram_user
    db.session.commit()

    return {'email': user.email}


@app.route('/api/telegram/logout', methods=['POST'])
def telegram_logout():
    telegram_id = request.form['telegram_id']

    user = User.query.filter_by(telegram_id=telegram_id).first()
    if not user:
        abort(403)

    user.telegram_user = None
    db.session.commit()

    return {'email': user.email}


@app.route('/api/telegram/link', methods=['POST'])
def telegram_link():
    link_id = request.form['link_id']

    link = db.session.get(Link, link_id)
    if not link:
        abort(404)

    return {
        'id': link.id,
        'short_url_domain': link.short_url_domain,
        'short_url_hash': link.short_url_hash,
        'short_url': link.short_url,
        'original_url': link.original_url,
        'created_at': link.created_at.strftime("%d.%m.%Y %H:%M")
    }


@app.route('/api/telegram/delete_link', methods=['POST'])
def telegram_delete_link():
    telegram_id = request.form['telegram_id']
    link_id = request.form['link_id']

    telegram_user = db.session.get(TelegramUser, telegram_id)
    if not telegram_user:
        telegram_user = create_telegram_user(telegram_id)

    link = db.session.get(Link, link_id)
    if not link:
        abort(404)

    if link.id_matches(telegram_user.user_id, telegram_user.id):
        db.session.delete(link)
        db.session.commit()

        return {'original_url': link.original_url}
    else:
        abort(403)


@app.route('/<short_url_hash>')
def redirect_to_original(short_url_hash):
    link = Link.query.filter_by(short_url_domain=request.host, short_url_hash=short_url_hash).first_or_404()
    return redirect(link.original_url)


with app.app_context():
    db.create_all()
    delete_old_links()

    app.run('0.0.0.0', 1000)
