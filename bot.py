import asyncio
import logging
from urllib.parse import urlparse

import requests
from aiogram import Dispatcher, Bot, Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery
from aiogram.utils.i18n import gettext as _, I18n, SimpleI18nMiddleware
from email_validator import validate_email, EmailNotValidError

from config import *

bot = Bot(BOT_TOKEN)
router = Router()

i18n = I18n(path="translations", default_locale="ru", domain="messages")
SimpleI18nMiddleware(i18n).setup(router)

domains_buttons = [[InlineKeyboardButton(text=domain, callback_data=domain) for domain in AVAILABLE_DOMAINS]]
domains_markup = InlineKeyboardMarkup(inline_keyboard=domains_buttons)


class ShortenState(StatesGroup):
    original_url = State()
    short_url_domain = State()


class LinkState(StatesGroup):
    email = State()
    password = State()


def is_url(url):
    try:
        result = urlparse(url)
        return all([result.scheme, result.netloc])
    except ValueError:
        return False


def is_email(email):
    try:
        validate_email(email)
        return True
    except EmailNotValidError:
        return False


@router.message(ShortenState.original_url)
async def original_url(message: Message, state: FSMContext):
    if not is_url(message.text):
        await message.answer(_('Необходимо ввести валидную ссылку!'), reply_markup=create_default_markup())
        return

    await state.update_data(original_url=message.text)
    await state.set_state(ShortenState.short_url_domain)

    await message.answer(
        _('Отлично! Теперь выбери один из доступных доменов для сокращения:'),
        reply_markup=domains_markup)


@router.callback_query(ShortenState.short_url_domain)
async def short_url_domain(callback: CallbackQuery, state: FSMContext):
    if callback.data not in AVAILABLE_DOMAINS:
        return

    await state.update_data(short_url_domain=callback.data)

    data = await state.get_data()
    await state.clear()

    response = requests.post('http://localhost/api/telegram/shorten', data={
        'telegram_id': callback.from_user.id,
        'original_url': data['original_url'],
        'short_url_domain': data['short_url_domain']
    })

    if response.status_code == 200:
        data = response.json()
        await callback.message.edit_text(
            _('Успешно!\nСокращённая ссылка: {short_url}').format(
                short_url=data['short_url']
            ), reply_markup=create_default_markup())

    elif response.status_code == 429:
        await callback.answer(_('Превышен лимит созданных ссылок! Удали старые, чтобы создать ещё!'), show_alert=True)

    else:
        await callback.answer(_('Внутренняя ошибка API, попробуй позже!'), show_alert=True)


@router.message(LinkState.email)
async def email(message: Message, state: FSMContext):
    if not is_email(message.text):
        await message.answer(_('Необходимо ввести валидную почту!'), reply_markup=create_default_markup())
        return

    await state.update_data(email=message.text)
    await state.set_state(LinkState.password)

    await message.answer(_('Отлично! Теперь введи пароль от своего аккаунта!'), reply_markup=create_default_markup())


@router.message(LinkState.password)
async def password(message: Message, state: FSMContext):
    await state.update_data(password=message.text)

    data = await state.get_data()
    await state.clear()

    response = requests.post('http://localhost/api/telegram/login', data={
        'telegram_id': message.from_user.id,
        'email': data['email'],
        'password': data['password']
    })

    if response.status_code == 200:
        data = response.json()
        await message.answer(
            _('Успешно! Теперь твой аккаунт привязан к {email}!').format(
                email=data['email']
            ), reply_markup=create_default_markup())

    elif response.status_code == 400:
        await message.answer(_('Неверные данные для входа!'),
                             reply_markup=create_default_markup())

    elif response.status_code == 409:
        await message.answer(_('Твой аккаунт уже привязан к аккаунту сайта! Сначала отвяжи его!'),
                             reply_markup=create_default_markup())

    else:
        await message.answer(_('Внутренняя ошибка API, попробуй позже!'),
                             reply_markup=create_default_markup())


@router.message(Command('start'))
async def start(message: Message):
    await message.answer(
        _('Привет! В этом боте ты можешь очень легко сократить любую ссылку. Начнём?'),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(
                text=_('Открыть меню'),
                callback_data='open_menu'
            )]
        ]))


@router.message(Command('menu'))
async def menu(message: Message):
    await start(message)


@router.callback_query(F.data == 'open_menu')
async def open_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()

    response = requests.post('http://localhost/api/telegram/account', data={
        'telegram_id': callback.from_user.id,
    })

    if response.status_code == 200:
        data = response.json()
        await callback.message.edit_text(
            _('Привязанный аккаунт: {email}\nВсего сокращений: {links_amount}/{links_limit}').format(
                email=data['email'] or _('Нет'),
                links_amount=data['links_amount'],
                links_limit=data['links_limit']
            ), reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text=_('Сократить ссылку'), callback_data='shorten_link')],
                    [InlineKeyboardButton(text=_('Привязать аккаунт'), callback_data='link_account')
                     if not data['email'] else
                     InlineKeyboardButton(text=_('Отвязать аккаунт'), callback_data='unlink_account')],
                    [InlineKeyboardButton(text=_('Созданные ссылки'), callback_data='created_links')]
                ]
            ))

    else:
        await callback.answer(_('Внутренняя ошибка API, попробуй позже!'), show_alert=True)


@router.callback_query(F.data == 'shorten_link')
async def shorten_link(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ShortenState.original_url)
    await callback.message.edit_text(
        _('Напиши ссылку, которую хочешь сократить!'),
        reply_markup=create_default_markup())


@router.callback_query(F.data == 'link_account')
async def link_account(callback: CallbackQuery, state: FSMContext):
    await state.set_state(LinkState.email)
    await callback.message.edit_text(
        _('Для начала, напиши почту, с которой регистрировал свой аккаунт!'),
        reply_markup=create_default_markup())


@router.callback_query(F.data == 'unlink_account')
async def unlink_account(callback: CallbackQuery):
    response = requests.post('http://localhost/api/telegram/logout', data={
        'telegram_id': callback.from_user.id,
    })

    if response.status_code == 200:
        data = response.json()
        await callback.message.edit_text(
            _('Успешно! Теперь твой аккаунт отвязан от {email}').format(
                email=data['email']
            ), reply_markup=create_default_markup())

    elif response.status_code == 403:
        await callback.answer(_('Твой аккаунт не был привязан к аккаунту сайта!'), show_alert=True)

    else:
        await callback.answer(_('Внутренняя ошибка API, попробуй позже!'), show_alert=True)


@router.callback_query(F.data == 'created_links')
async def created_links(callback: CallbackQuery):
    response = requests.post('http://localhost/api/telegram/account', data={
        'telegram_id': callback.from_user.id,
    })

    if response.status_code == 200:
        data = response.json()
        created_links = data['created_links']

        if not created_links:
            await callback.answer(_('Не найдено не одной созданной тобой ссылки!'), show_alert=True)
            return

        link_rows = [created_links[index:index + 4] for index in range(0, len(created_links), 4)]
        link_buttons = [[
            InlineKeyboardButton(
                text=data['short_url_hash'],
                callback_data=f"info_{data['id']}"
            ) for data in row] for row in link_rows
        ]

        await callback.message.edit_text(
            _('Выбери ссылку из списка:'),
            reply_markup=create_default_markup(link_buttons))

    else:
        await callback.answer(_('Внутренняя ошибка API, попробуй позже!'), show_alert=True)


@router.callback_query(F.data.startswith('info'))
async def link_info(callback: CallbackQuery):
    response = requests.post('http://localhost/api/telegram/link', data={
        'link_id': callback.data.split('_')[1],
    })

    if response.status_code == 200:
        data = response.json()
        await callback.message.edit_text(_('Информация о ссылке:'
                                           '\n\nСокращённая ссылка: {short_url}'
                                           '\nОригинальная ссылка: {original_url}'
                                           '\nДата создания: {created_at}'
                                           ).format(
            short_url=data['short_url'],
            original_url=data['original_url'],
            created_at=data['created_at']
        ), reply_markup=create_default_markup(
            [[InlineKeyboardButton(text=_('Удалить ссылку'), callback_data=f"delete_{data['id']}")]]
        ))

    elif response.status_code == 404:
        await callback.answer(_('Информация об этой ссылке не найдена!'), show_alert=True)

    else:
        await callback.answer(_('Внутренняя ошибка API, попробуй позже!'), show_alert=True)


@router.callback_query(F.data.startswith('delete'))
async def delete_link(callback: CallbackQuery):
    response = requests.post('http://localhost/api/telegram/delete_link', data={
        'telegram_id': callback.from_user.id,
        'link_id': callback.data.split('_')[1]
    })

    if response.status_code == 200:
        data = response.json()
        await callback.message.edit_text(
            _('Ссылка {original_url} успешно удалена!').format(
                original_url=data['original_url']
            ), reply_markup=create_default_markup())

    elif response.status_code == 403:
        await callback.answer(_('У тебя нет доступа к удалению этой ссылки!'), show_alert=True)

    elif response.status_code == 404:
        await callback.answer(_('Информация об этой ссылке не найдена!'), show_alert=True)

    else:
        await callback.answer(_('Внутренняя ошибка API, попробуй позже!'), show_alert=True)


def create_default_markup(buttons=None):
    if buttons is None:
        buttons = []

    return InlineKeyboardMarkup(inline_keyboard=buttons + [
        [InlineKeyboardButton(
            text=_('Вернуться в меню'),
            callback_data='open_menu')
        ]
    ])


async def main():
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(router)

    await bot.delete_webhook(drop_pending_updates=True)
    await dispatcher.start_polling(bot, allowed_updates=dispatcher.resolve_used_update_types())


logging.basicConfig(level=logging.INFO)
asyncio.run(main())
