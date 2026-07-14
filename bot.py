import os
import json
import asyncio
import re
import datetime
import time
import threading
import random  

from telethon import events
from telethon import TelegramClient, Button
from telethon.errors import SessionPasswordNeededError, FloodWaitError
from telethon.sessions import StringSession

import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice

API_ID = 22651991
API_HASH = 'ecad214ecff6a5cd90fc141d4e32f597'
BOT_TOKEN = "8767956357:AAFZG_FdMUOwBIn1vFOdyHQHmjbQlMlWHUI"
REG_ID = 1724716
REG_HASH = '00b2d8f59c12c1b9a4bc63b70b461b2f'
PAY_TOKEN = "8767956357:AAFZG_FdMUOwBIn1vFOdyHQHmjbQlMlWHUI"

ACC_FILE = 'registered_accounts.json'
NUM_FILE = 'numbers_for_sale.json'
USER_FILE = 'user_data.json'
CONF_FILE = 'bot_settings.json'

client = TelegramClient('BotSession', API_ID, API_HASH)
bot = telebot.TeleBot(BOT_TOKEN)
pay_token = PAY_TOKEN

BOT_ID = None  # شناسه ربات در اینجا هنگام اجرا برای بررسی سریع ذخیره می‌شود

# قفل برای جلوگیری از خرید همزمان یک شماره
purchase_lock = asyncio.Lock()

u_clients = {}
code_reqs = {}
u_sessions = {}
avail_nums = {}
syyad_users = {}

syyad_conf = {
    'admin_ids': [],
    'star_to_toman_rate': 4000,
    'maintenance_mode': False,
    'publish_channel_id': None,
    'sections': {},
    'forced_sub_enabled': False,      # وضعیت فعال‌سازی عضویت اجباری جدید
    'forced_sub_channels': {},         # ذخیره کانال‌های اضافه شده {chat_id: {"title": "", "invite_link": ""}}
    'referral_enabled': False,        # وضعیت سیستم زیرمجموعه‌گیری (دعوت از دوستان)
    'referral_reward': 0,              # مقدار پاداش به تومان برای هر دوست
    'card_number': 'تنظیم نشده است',    # شماره کارت برای کارت به کارت
    'card_holder': 'تنظیم نشده است'     # نام صاحب کارت
}

def load(fpath, d_val):
    if os.path.exists(fpath):
        with open(fpath, 'r', encoding='utf-8') as file:
            try:
                return json.load(file)
            except json.JSONDecodeError:
                return d_val
    return d_val

def save(fpath, data):
    with open(fpath, 'w', encoding='utf-8') as file:
        json.dump(data, file, indent=4, ensure_ascii=False)

def load_all():
    global u_sessions, avail_nums, syyad_users, syyad_conf
    u_sessions = load(ACC_FILE, {})
    avail_nums = load(NUM_FILE, {})
    syyad_users = load(USER_FILE, {})
    loaded_settings = load(CONF_FILE, {})

    syyad_conf.update(loaded_settings)
    
    if 'sections' not in syyad_conf:
        syyad_conf['sections'] = {}
    elif isinstance(syyad_conf['sections'], list):
        syyad_conf['sections'] = {sec: 5000 for sec in syyad_conf['sections'] if isinstance(sec, str)}

    # مقادیر پیش‌فرض عضویت اجباری جدید
    if 'forced_sub_enabled' not in syyad_conf:
        syyad_conf['forced_sub_enabled'] = False
    if 'forced_sub_channels' not in syyad_conf:
        syyad_conf['forced_sub_channels'] = {}

    # مقادیر پیش‌فرض سیستم دعوت از دوستان
    if 'referral_enabled' not in syyad_conf:
        syyad_conf['referral_enabled'] = False
    if 'referral_reward' not in syyad_conf:
        syyad_conf['referral_reward'] = 0

    # تنظیمات کارت پرداخت تومان جدید پیش‌فرض
    if 'card_number' not in syyad_conf:
        syyad_conf['card_number'] = "تنظیم نشده است"
    if 'card_holder' not in syyad_conf:
        syyad_conf['card_holder'] = "تنظیم نشده است"

    if '6806810777' not in syyad_conf['admin_ids']:
        syyad_conf['admin_ids'].append('6806810777')

def save_all():
    save(ACC_FILE, u_sessions)
    save(NUM_FILE, avail_nums)
    save(CONF_FILE, syyad_conf)
    save(USER_FILE, syyad_users)

def get_syyad_bal(uid):
    uid_str = str(uid)
    if uid_str not in syyad_users:
        syyad_users[uid_str] = {}

    syyad_users[uid_str].setdefault('points', 0) 
    save(USER_FILE, syyad_users)
    return syyad_users[uid_str]

def is_adm(uid):
    return str(uid) in syyad_conf['admin_ids']

def is_under_maintenance(uid):
    return syyad_conf.get('maintenance_mode', False) and not is_adm(uid)

# --- سیستم بررسی عضویت اجباری جدید ---
def check_user_subscriptions(user_id):
    if is_adm(user_id):
        return True, []
        
    if not syyad_conf.get('forced_sub_enabled', False):
        return True, []
        
    channels = syyad_conf.get('forced_sub_channels', {})
    if not channels:
        return True, []
        
    unsubscribed = []
    for chat_id, info in channels.items():
        try:
            member = bot.get_chat_member(int(chat_id), user_id)
            if member.status in ['left', 'kicked']:
                unsubscribed.append((chat_id, info))
        except Exception:
            pass
            
    if unsubscribed:
        return False, unsubscribed
    return True, []

async def send_force_sub_msg(event, unsub_channels):
    buttons = []
    for chat_id, info in unsub_channels:
        title = info.get('title', 'کانال عضویت')
        link = info.get('invite_link', '#')
        buttons.append([Button.url(f"📢 {title}", link)])
        
    buttons.append([Button.inline("🔄 بررسی عضویت", data="check_sub")])
    
    text = (
        "⚠️ **متاسفیم، برای استفاده از ربات ابتدا باید عضو کانال‌های زیر شوید!**\n\n"
        "لطفاً در کانال‌های زیر عضو شده و سپس روی دکمه بررسی کلیک کنید 👇"
    )
    
    if isinstance(event, events.CallbackQuery.Event):
        await event.edit(text, buttons=buttons, parse_mode='markdown')
    else:
        await event.respond(text, buttons=buttons, parse_mode='markdown')


# --- سیستم دعوت از دوستان (زیرمجموعه‌گیری) و بررسی شرایط ---
async def check_and_apply_referral(user_id):
    uid_str = str(user_id)
    user_data = get_syyad_bal(uid_str)
    referrer_id = user_data.get('referred_by')
    
    if syyad_conf.get('referral_enabled', False) and referrer_id and not user_data.get('referral_rewarded'):
        is_sub, _ = check_user_subscriptions(user_id)
        if is_sub:
            reward = syyad_conf.get('referral_reward', 0)
            if reward > 0:
                ref_data = get_syyad_bal(referrer_id)
                ref_data['points'] = ref_data.get('points', 0) + reward
                user_data['referral_rewarded'] = True
                save_all()
                
                try:
                    await client.send_message(
                        int(referrer_id),
                        f"🎉 **یک دوست جدید از طریق لینک شما عضو شد!**\n\n"
                        f"شما پاداشی به مبلغ `{reward:,}` تومان برای عضویت موفقیت‌آمیز او دریافت کردید."
                    )
                except Exception:
                    pass

async def show_u_invite_menu(event):
    uid = str(event.sender_id)
    bot_info = await client.get_me()
    bot_username = bot_info.username
    invite_link = f"https://t.me/{bot_username}?start=ref_{uid}"
    
    reward = syyad_conf.get('referral_reward', 0)
    enabled = syyad_conf.get('referral_enabled', False)
    
    if enabled:
        status_text = f"🟢 سیستم پاداش فعال است!\n🎁 بابت دعوت از هر دوست که در کانال‌های اجباری عضو شود، `{reward:,}` تومان دریافت خواهید کرد."
    else:
        status_text = "🔴 سیستم پاداش در حال حاضر توسط مدیریت غیرفعال شده است."
        
    message = (
        f"**👥 برنامه دعوت از دوستان (زیرمجموعه‌گیری)**\n\n"
        f"{status_text}\n\n"
        f"🔗 **لینک دعوت اختصاصی شما:**\n`{invite_link}`\n\n"
        f"لینک را کپی کرده و با دوستان خود به اشتراک بگذارید تا موجودی رایگان دریافت کنید!"
    )
    
    buttons = [[Button.inline("بازگشت به منوی اصلی", data="user_main_menu")]]
    await event.edit(message, parse_mode='markdown', buttons=buttons)


def run_poll():
    bot.polling(none_stop=True)

async def init_acc(phone, api_id, api_hash, sess_str):
    if phone in u_clients and u_clients[phone].is_connected():
        return

    u_client = TelegramClient(StringSession(sess_str), api_id, api_hash)

    @u_client.on(events.NewMessage(incoming=True, chats=777000))
    async def proc_code_msg(event):
        global code_reqs
        code_match = re.search(r'Login code: (\d+)', event.message.text)
        if not code_match:
            code_match = re.search(r'\b(\d{5,})\b', event.message.text)

        if code_match:
            code = code_match.group(1)
            buyer_id = code_reqs.get(phone)

            if buyer_id:
                await client.send_message(
                    int(buyer_id),
                    f"**کد با موفقیت دریافت شد**\n\n"
                    f"شماره: `{phone}`\n"
                    f"کد ورود: `{code}`"
                )
                acc_details = u_sessions.get(phone, {})
                two_fa_pass = acc_details.get('two_factor_password', 'وجود ندارد')
                if two_fa_pass and two_fa_pass != "وجود ندارد":
                    await client.send_message(
                        int(buyer_id),
                        f"رمز تایید دو مرحله‌ای: `{two_fa_pass}`"
                    )

                if phone in code_reqs:
                    del code_reqs[phone]
            raise events.StopPropagation

    try:
        await u_client.connect()
        if not await u_client.is_user_authorized():
            if phone in u_clients:
                del u_clients[phone]
            return
        u_clients[phone] = u_client
    except Exception:
        if phone in u_clients:
            del u_clients[phone]

async def run_accs():
    for phone, details in u_sessions.items():
        api_id = details.get('api_id')
        api_hash = details.get('api_hash')
        sess_str = details.get('session_str')
        if api_id and api_hash and sess_str:
            asyncio.create_task(init_acc(phone, api_id, api_hash, sess_str))

async def edit_post(phone):
    if syyad_conf.get('publish_channel_id') and phone in avail_nums:
        num_details = avail_nums[phone]
        msg_id = num_details.get('publish_message_id')
        if msg_id:
            try:
                orig_msg = await client.get_messages(syyad_conf['publish_channel_id'], ids=msg_id)
                if orig_msg:
                    new_text = f"#فروخته_شد\n\n{orig_msg.text}"
                    await client.edit_message(syyad_conf['publish_channel_id'], msg_id, new_text)
            except Exception:
                pass

# تابع پیشرفته افزودن شماره
async def add_num(event):
    async with client.conversation(event.sender_id, timeout=600) as conv:
        await conv.send_message("📞 شماره‌ای را که می‌خواهید اضافه کنید ارسال کنید (به همراه کد کشور و +):", buttons=[[Button.inline("لغو", data='cancel_op')]])
        phone_resp = await conv.get_response()

        if phone_resp.text == 'لغو':
             await conv.send_message("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به منوی اصلی", data='main_admin_menu')]])
             return None, None

        phone = phone_resp.text.strip()

        if not phone.startswith('+') or not phone[1:].isdigit():
            await conv.send_message("❌ شماره تلفن نامعتبر است.", buttons=[[Button.inline("بازگشت به منوی اصلی", data='main_admin_menu')]])
            return None, None

        if phone in u_sessions:
            await conv.send_message("❌ این شماره قبلاً در ربات ثبت شده است.", buttons=[[Button.inline("بازگشت به منوی اصلی", data='main_admin_menu')]])
            return None, None

        new_client = None
        try:
            new_client = TelegramClient(StringSession(), REG_ID, REG_HASH)
            await new_client.connect()

            two_fa_pass = "وجود ندارد"
            code_req_info = await new_client.send_code_request(phone)
            await conv.send_message("📩 کد به شماره ارسال شد، لطفاً کد دریافتی را بفرستید:", buttons=[[Button.inline("لغو", data='cancel_op')]])

            code_resp = await conv.get_response()
            if code_resp.text == 'لغو':
                await conv.send_message("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به منوی اصلی", data='main_admin_menu')]])
                return None, None

            ver_code = code_resp.text.strip()

            try:
                await new_client.sign_in(
                    phone=phone,
                    code=ver_code,
                    phone_code_hash=code_req_info.phone_code_hash
                )
            except SessionPasswordNeededError:
                await conv.send_message("🔒 حساب کاربری با تایید دو مرحله‌ای محافظت می‌شود. لطفاً رمز عبور را ارسال کنید:", buttons=[[Button.inline("لغو", data='cancel_op')]])

                pass_resp = await conv.get_response()
                if pass_resp.text == 'لغو':
                    await conv.send_message("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به منوی اصلی", data='main_admin_menu')]])
                    return None, None

                two_fa_pass = pass_resp.text.strip()
                await new_client.sign_in(password=two_fa_pass)

            sess_str = new_client.session.save()
            new_acc_details = {
                'api_id': REG_ID,
                'api_hash': REG_HASH,
                'session_str': sess_str,
                'two_factor_password': two_fa_pass
            }

            await conv.send_message("✅ حساب کاربری با موفقیت ثبت و متصل شد!")

            # درخواست انتخاب مستقیم دسته‌بندی برای قرار دادن شماره در آن
            sections = syyad_conf.get('sections', {})
            if not sections:
                await conv.send_message("⚠️ در حال حاضر هیچ دسته‌ای در ربات اضافه نشده است! لطفاً عملیات را لغو کرده و ابتدا یک دسته اضافه کنید.", buttons=[[Button.inline("لغو", data="cancel_op")]])
                return None, None

            section_buttons = []
            for sec in sections.keys():
                section_buttons.append([Button.inline(sec, data=f"sel_sec:{sec}")])
            section_buttons.append([Button.inline("لغو", data="cancel_op")])

            await conv.send_message("📂 **دسته‌بندی مورد نظر برای افزودن این شماره را انتخاب کنید:**", buttons=section_buttons)
            
            press_event = await conv.wait_event(events.CallbackQuery(chats=event.sender_id))
            data = press_event.data.decode()
            if data == 'cancel_op':
                await conv.send_message("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به منوی اصلی", data='main_admin_menu')]])
                await press_event.answer()
                return None, None

            selected_section = data.split(':', 1)[1]
            await press_event.answer(f"دسته‌بندی انتخاب شد: {selected_section}")

            price_toman = sections.get(selected_section, 0)
            num_name = selected_section

            sale_info = {
                "price_points": price_toman, 
                "country": num_name, 
                "section": selected_section,
                "status": "available",
                "added_by": str(event.sender_id),
                "buyer_id": None,
                "booked_by": None,
                "booking_time": None,
                "expiry_time": None,
                "deposit_paid_stars": None,
                "publish_message_id": None
            }
            
            if syyad_conf.get('publish_channel_id'):
                pub_text = (
                    f"**📞 شماره جدید برای فروش موجود شد**\n\n"
                    f"📂 **دسته‌بندی:** {selected_section}\n"
                    f"💰 **قیمت:** `{price_toman:,}` تومان\n"
                )
                try:
                    sent_msg = await client.send_message(
                        syyad_conf['publish_channel_id'],
                        pub_text,
                        parse_mode='markdown'
                    )
                    sale_info["publish_message_id"] = sent_msg.id
                except Exception as e:
                     await conv.send_message(f"⚠️ امکان ارسال به کانال وجود ندارد: {e}")

            await conv.send_message(
                f"✅ شماره `{phone}` با موفقیت در دسته‌بندی `{selected_section}` قرار گرفت و با قیمت مصوب `{price_toman:,}` تومان برای فروش عرضه شد.",
                parse_mode='markdown',
                buttons=[[Button.inline("بازگشت به منوی اصلی", data='main_admin_menu')]]
            )

            return {phone: new_acc_details}, {phone: sale_info}

        except FloodWaitError as e:
            await conv.send_message(f"❌ خطا به دلیل محدودیت درخواست‌ها رخ داد. لطفاً {e.seconds} ثانیه منتظر بمانید.", buttons=[[Button.inline("بازگشت به منوی اصلی", data='main_admin_menu')]])
            return None, None
        except Exception as e:
            await conv.send_message(f"❌ خطایی رخ داد: {str(e)}", buttons=[[Button.inline("بازگشت به منوی اصلی", data='main_admin_menu')]])
            return None, None
        finally:
            if new_client and new_client.is_connected():
                await new_client.disconnect()

async def show_a_nums(event):
    if not avail_nums:
        await event.edit("در حال حاضر هیچ شماره‌ای اضافه نشده است.", buttons=[[Button.inline("بازگشت به بخش شماره‌ها", data="admin_numbers_section")]])
        return

    lines = []
    buttons = []

    for phone, details in avail_nums.items():
        status = details.get('status', 'N/A')
        emoji = "🟢" if status == 'available' else "🔴"
        txt = "موجود" if status == 'available' else f"فروخته شده به کاربر `{details.get('buyer_id', 'نامشخص')}`"

        lines.append(
            f"📞 شماره: `{phone}`\n"
            f"📂 دسته‌بندی: {details.get('section', 'دسته‌بندی نشده')}\n"
            f"💰 قیمت: {details.get('price_points', 0):,} تومان\n"
            f"{emoji} وضعیت: {txt}\n"
            f"--------------------"
        )
        buttons.append([Button.inline(f"{phone} ({txt})", data=f"view_specific_number:{phone}")])

    msg = "**لیست شماره‌های اضافه شده:**\n\n" + "\n".join(lines)
    buttons.append([Button.inline("بازگشت به بخش شماره‌ها", data="admin_numbers_section")])
    await event.edit(msg, buttons=buttons, parse_mode='markdown')

async def show_a_del(event):
    if not avail_nums:
        await event.edit("در حال حاضر شماره‌ای برای حذف وجود ندارد.", buttons=[[Button.inline("بازگشت به بخش شماره‌ها", data="admin_numbers_section")]])
        return

    buttons = []
    for phone in avail_nums:
        buttons.append([Button.inline(f"❌ حذف شماره {phone}", data=f"delete_number_confirm:{phone}")])

    buttons.append([Button.inline("بازگشت به بخش شماره‌ها", data="admin_numbers_section")])
    await event.edit("شماره‌ای را که می‌خواهید حذف کنید انتخاب کنید:", buttons=buttons)

async def show_a_list(event):
    adm_list = "\n".join([f"- `{adm_id}`" for adm_id in syyad_conf['admin_ids']]) if syyad_conf['admin_ids'] else "در حال حاضر ادمینی وجود ندارد."
    await event.edit(
        f"**لیست ادمین‌ها:**\n{adm_list}",
        buttons=[[Button.inline("بازگشت به بخش ادمین‌ها", data="admin_admins_section")]],
        parse_mode='markdown'
    )

# نمایش اصلی پنل کاربری
async def show_u_main(event):
    uid = str(event.sender_id)
    user_bal = get_syyad_bal(uid)
    balance = user_bal.get('points', 0)
    
    send_func = event.respond if isinstance(event, events.NewMessage.Event) else event.edit
    
    text = (
        f"**👤 به ربات خرید شماره مجازی خوش آمدید**\n\n"
        f"💰 **موجودی فعلی شما:** `{balance:,}` تومان\n\n"
        f"لطفاً یکی از گزینه‌های زیر را انتخاب کنید 👇"
    )
    
    buttons = [
        [
            Button.inline('🛒 خرید شماره', 'user_buy_number_menu'),
            Button.inline('💰 افزایش موجودی', 'user_charge_points_menu')
        ],
        [
            Button.inline('👥 دعوت از دوستان', 'user_invite_friends_menu')
        ]
    ]
    
    if is_adm(uid):
        buttons.append([Button.inline('🛠️ پنل مدیریت', 'main_admin_menu')])
        
    await send_func(text, parse_mode='markdown', buttons=buttons)

# نمایش عمودی دسته‌بندی‌ها به همراه قیمت‌ها
async def show_u_ctry(event):
    sections = syyad_conf.get('sections', {})
    if not sections:
        await event.edit("⚠️ در حال حاضر هیچ دسته‌بندی برای خرید وجود ندارد.", buttons=[[Button.inline("بازگشت به منوی اصلی", data="user_main_menu")]])
        return
    
    counts = {sec: 0 for sec in sections.keys()}
    for phone, details in avail_nums.items():
        if details.get('status') == 'available':
            sec_name = details.get('section')
            if sec_name in counts:
                counts[sec_name] += 1
                
    buttons = []
    for sec, price in sections.items():
        count = counts.get(sec, 0)
        buttons.append([Button.inline(f"📂 {sec} | 💰 {price:,} تومان ({count} موجود)", data=f"confirm_sec_buy:{sec}")])

    buttons.append([Button.inline("بازگشت به منوی اصلی", data="user_main_menu")])
    await event.edit("📋 لطفاً دسته‌بندی مورد نظر را برای خرید انتخاب کنید:", buttons=buttons)


# --- بخش پیشرفته افزایش موجودی (ستاره + تومان) ---
async def show_u_chrg(event):
    uid = str(event.sender_id)
    user_bal = get_syyad_bal(uid)
    balance = user_bal.get('points', 0)
    rate = syyad_conf.get('star_to_toman_rate', 4000)
    
    message = (
        f"**💰 بخش افزایش موجودی**\n\n"
        f"💵 **موجودی فعلی شما:** `{balance:,}` تومان\n"
        f"🌟 **نرخ تبدیل هر ستاره:** `{rate:,}` تومان\n\n"
        f"لطفاً روش شارژ حساب مناسب خود را از پایین انتخاب کنید 👇"
    )
    
    buttons = [
        [
            Button.inline("🌟 شارژ با ستاره تلگرام", 'user_charge_by_stars_flow'),
            Button.inline("💳 شارژ با تومان (کارت به کارت)", 'user_charge_by_toman_flow')
        ],
        [Button.inline("بازگشت به منوی اصلی", data="user_main_menu")]
    ]
    await event.edit(message, parse_mode='markdown', buttons=buttons)


# پرداخت با ستاره تلگرام
async def hndl_u_star_flow(event):
    uid = str(event.sender_id)
    rate = syyad_conf.get('star_to_toman_rate', 4000)
    
    async with client.conversation(event.sender_id, timeout=120) as conv:
        await conv.send_message(
            f"🌟 **شارژ با ستاره تلگرام**\n\n"
            f"قیمت فعلی هر ستاره: `{rate:,}` تومان\n\n"
            f"لطفاً تعداد ستاره‌هایی که می‌خواهید شارژ کنید را بفرستید:",
            buttons=[[Button.inline("لغو", data='cancel_op')]]
        )
        
        resp = await conv.get_response()
        if resp.text == 'لغو':
            await conv.send_message("عملیات پرداخت لغو شد.", buttons=[[Button.inline("بازگشت به بخش افزایش موجودی", data='user_charge_points_menu')]])
            return
        
        stars_text = resp.text.strip()
        if not stars_text.isdigit() or int(stars_text) <= 0:
            await conv.send_message("⚠️ لطفاً تعداد ستاره‌ها را به صورت عدد صحیح و مثبت وارد کنید.", buttons=[[Button.inline("بازگشت به بخش افزایش موجودی", data='user_charge_points_menu')]])
            return
        
        num_stars = int(stars_text)
        toman_amount = num_stars * rate
        
        prices = [LabeledPrice(label=f"شارژ {num_stars} ستاره", amount=num_stars)]
        
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            None,
            lambda: bot.send_invoice(
                chat_id=event.sender_id,
                title="شارژ موجودی با ستاره",
                description=f"پرداخت {num_stars} ستاره برای دریافت {toman_amount:,} تومان اعتبار در ربات.",
                provider_token=pay_token,
                currency="XTR",
                prices=prices,
                start_parameter=f"charge_stars_{num_stars}",
                invoice_payload=f"new_charge_stars:{num_stars}:{toman_amount}"
            )
        )
        await conv.send_message("💳 فاکتور پرداخت با موفقیت ایجاد شد! لطفاً با دکمه زیر فاکتور اقدام به پرداخت کنید.")


# --- پرداخت کارت به کارت (تومان) با تغییر دو رقم آخر جهت شناسایی ---
async def hndl_u_toman_flow(event):
    uid = str(event.sender_id)
    card_num = syyad_conf.get('card_number', 'تنظیم نشده است')
    card_holder = syyad_conf.get('card_holder', 'تنظیم نشده است')
    
    if card_num == 'تنظیم نشده است' or card_holder == 'تنظیم نشده است':
        await event.respond("⚠️ متاسفیم، اطلاعات کارت بانکی هنوز توسط مدیریت تنظیم نشده است.")
        return

    async with client.conversation(event.sender_id, timeout=300) as conv:
        await conv.send_message(
            "💳 **شارژ موجودی تومان (کارت به کارت)**\n\n"
            "لطفاً مبلغی را که می‌خواهید به تومان شارژ کنید بفرستید (مثال: `100000`):",
            buttons=[[Button.inline("لغو", data='cancel_op')]]
        )
        
        resp = await conv.get_response()
        if resp.text == 'لغو':
            await conv.send_message("عملیات پرداخت لغو شد.", buttons=[[Button.inline("بازگشت به بخش افزایش موجودی", data='user_charge_points_menu')]])
            return
        
        amount_text = resp.text.strip()
        if not amount_text.isdigit() or int(amount_text) <= 0:
            await conv.send_message("⚠️ لطفاً یک مبلغ معتبر و مثبت ارسال کنید.", buttons=[[Button.inline("بازگشت به بخش افزایش موجودی", data='user_charge_points_menu')]])
            return
        
        amount = int(amount_text)
        
        # تغییر رندوم دو رقم آخر برای پیگیری تراکنش
        if amount < 100:
            modified_toman = amount + random.randint(10, 99)
        else:
            amount_str = str(amount)
            modified_toman = int(amount_str[:-2] + str(random.randint(10, 99)))
            
        rial_amount = modified_toman * 10
        
        payment_text = (
            f"💳 **اطلاعات واریز بانکی**\n\n"
            f"لطفاً مبلغ مشخص شده در زیر را دقیقاً به شماره کارت زیر واریز کنید:\n\n"
            f"👤 **صاحب کارت:** `{card_holder}`\n"
            f"💳 **شماره کارت:** `{card_num}`\n\n"
            f"💰 **مبلغ به تومان:** `{modified_toman:,}` تومان\n"
            f"💰 **مبلغ به ریال:** `{rial_amount:,}` ریال\n\n"
            f"⚠️ **نکته بسیار مهم:** لطفاً مبلغ فوق را **دقیقاً با همان دو رقم آخر تصادفی** واریز کنید تا پرداخت شما به راحتی قابل پیگیری و تایید باشد.\n\n"
            f"📸 پس از انجام واریز، **تصویر فیش واریزی (رسید)** را مستقیماً در اینجا ارسال کنید تا بررسی و تایید شود."
        )
        
        buttons = [
            [Button.inline(f"💳 شماره کارت: {card_num}", data=f"copy_text:{card_num}")],
            [Button.inline(f"💰 ریال: {rial_amount}", data=f"copy_text:{rial_amount}")],
            [Button.inline("❌ لغو عملیات", data="cancel_op")]
        ]
        
        await conv.send_message(payment_text, parse_mode='markdown', buttons=buttons)
        
        # انتظار برای دریافت عکس رسید پرداخت
        photo_resp = await conv.get_response()
        
        if photo_resp.text == 'لغو' or photo_resp.text == '/start':
            await conv.send_message("عملیات پرداخت لغو شد.", buttons=[[Button.inline("بازگشت به منوی اصلی", data='user_main_menu')]])
            return
            
        if not photo_resp.photo:
            await conv.send_message("❌ شما تصویر فیش واریزی را به درستی ارسال نکردید. عملیات لغو شد.", buttons=[[Button.inline("بازگشت به بخش افزایش موجودی", data='user_charge_points_menu')]])
            return
        
        await conv.send_message("⏳ **لطفاً منتظر بمانید...**\nرسید شما برای مدیریت ارسال شد و در حال بررسی است.")
        
        # ارسال اطلاعات برای ادمین
        user_info = await client.get_entity(int(uid))
        username = f"@{user_info.username}" if user_info.username else "بدون آیدی"
        first_name = user_info.first_name or "بدون نام"
        
        admin_msg = (
            f"🔔 **یک درخواست واریز دستی جدید منتظر تایید است**\n\n"
            f"👤 **کاربر:** {first_name} ({username})\n"
            f"🆔 **شناسه کاربر:** `{uid}`\n"
            f"💰 **مبلغ درخواستی:** `{modified_toman:,}` تومان (`{rial_amount:,}` ریال)\n\n"
            f"ابتدا واریز شدن این مبلغ دقیق به حسابتان را بررسی کنید، سپس تایید یا رد کنید:"
        )
        
        admin_buttons = [
            [
                Button.inline("✅ تایید", data=f"admin_approve_dep:{uid}:{modified_toman}"),
                Button.inline("❌ رد", data=f"admin_reject_dep:{uid}")
            ]
        ]
        
        # ارسال فیش برای تمام ادمین‌های ربات
        for adm_id in syyad_conf['admin_ids']:
            try:
                await client.send_file(
                    int(adm_id),
                    photo_resp.photo,
                    caption=admin_msg,
                    buttons=admin_buttons,
                    parse_mode='markdown'
                )
            except Exception:
                pass


# منوی پیشرفته مدیریت ادمین
async def hndl_a_main(event):
    send_func = event.respond if isinstance(event, events.NewMessage.Event) else event.edit
    await send_func(
        '**⚙️ پنل مدیریت ربات**', parse_mode='markdown',
        buttons=[
            [
                Button.inline('📁 مدیریت شماره‌ها', 'admin_numbers_section'),
                Button.inline('👥 بخش ادمین‌ها', 'admin_admins_section')
            ],
            [
                Button.inline('📊 تراکنش‌ها و فروش', 'admin_sales_section'),
                Button.inline('💰 موجودی و شارژها', 'admin_balance_section')
            ],
            [
                Button.inline('📢 عضویت اجباری', 'admin_forced_sub_menu'),
                Button.inline('👥 دعوت از دوستان', 'admin_referral_menu')
            ],
            [
                Button.inline('💳 اطلاعات پرداخت', 'admin_payment_info_menu'),
                Button.inline('🛠️ وضعیت تعمیرات (تعطیلی)', 'admin_maintenance_toggle_menu')
            ],
            [
                Button.inline('📥 دریافت بکاپ دیتابیس', 'admin_backup_db'),
                Button.inline('📤 بازیابی دیتابیس', 'admin_restore_db')
            ],
            [
                Button.inline('↩️ بازگشت به منوی کاربری', 'user_main_menu')
            ]
        ]
    )

async def hndl_a_nums(event):
    await event.edit(
        '**📁 مدیریت شماره‌ها**', parse_mode='markdown',
        buttons=[
            [
                Button.inline('➕ افزودن شماره جدید', 'add_new_number'),
                Button.inline('🗂️ مدیریت دسته‌بندی‌ها', 'admin_manage_sections')
            ],
            [
                Button.inline('📋 مشاهده شماره‌های موجود', 'view_added_numbers'),
                Button.inline('🗑️ حذف شماره‌های نمایش داده شده', 'delete_displayed_numbers')
            ],
            [
                Button.inline('بازگشت', 'main_admin_menu')
            ]
        ]
    )

# --- مدیریت اطلاعات پرداخت برای مدیریت ---
async def hndl_a_payment_info_menu(event):
    card_num = syyad_conf.get('card_number', 'تنظیم نشده است')
    card_holder = syyad_conf.get('card_holder', 'تنظیم نشده است')
    
    message = (
        f"**💳 تنظیمات اطلاعات حساب پرداخت (تومان)**\n\n"
        f"👤 **نام صاحب کارت:** `{card_holder}`\n"
        f"💳 **شماره کارت:** `{card_num}`\n\n"
        f"از اینجا می‌توانید اطلاعات کارتی را که به کاربران هنگام شارژ دستی حساب نشان داده می‌شود، ویرایش کنید."
    )
    buttons = [
        [
            Button.inline("👤 ویرایش نام صاحب کارت", 'admin_edit_card_holder'),
            Button.inline("💳 ویرایش شماره کارت", 'admin_edit_card_number')
        ],
        [Button.inline("بازگشت به پنل ادمین", 'main_admin_menu')]
    ]
    await event.edit(message, parse_mode='markdown', buttons=buttons)

async def hndl_a_edit_card_holder(event):
    async with client.conversation(event.sender_id, timeout=120) as conv:
        await conv.send_message("👤 لطفاً نام جدید صاحب حساب را ارسال کنید:", buttons=[[Button.inline("لغو", data='cancel_to_payment_menu')]])
        resp = await conv.get_response()
        if resp.text == 'لغو':
            await conv.send_message("ویرایش لغو شد.", buttons=[[Button.inline("بازگشت به تنظیمات کارت", data='admin_payment_info_menu')]])
            return
        
        new_holder = resp.text.strip()
        syyad_conf['card_holder'] = new_holder
        save_all()
        await conv.send_message(f"✅ نام صاحب کارت با موفقیت تغییر یافت به: `{new_holder}`", buttons=[[Button.inline("بازگشت به تنظیمات کارت", data='admin_payment_info_menu')]])

async def hndl_a_edit_card_number(event):
    async with client.conversation(event.sender_id, timeout=120) as conv:
        await conv.send_message("💳 شماره کارت جدید را ارسال کنید (فقط عدد و بدون فاصله):", buttons=[[Button.inline("لغو", data='cancel_to_payment_menu')]])
        resp = await conv.get_response()
        if resp.text == 'لغو':
            await conv.send_message("ویرایش لغو شد.", buttons=[[Button.inline("بازگشت به تنظیمات کارت", data='admin_payment_info_menu')]])
            return
        
        new_num = resp.text.strip().replace(" ", "")
        syyad_conf['card_number'] = new_num
        save_all()
        await conv.send_message(f"✅ شماره کارت با موفقیت تغییر یافت به: `{new_num}`", buttons=[[Button.inline("بازگشت به تنظیمات کارت", data='admin_payment_info_menu')]])


# --- تهیه نسخه پشتیبان دیتابیس و بازگردانی (Backup & Restore) ---
async def hndl_a_backup_db(event):
    await event.answer("⏳ در حال تهیه نسخه پشتیبان کامل از اطلاعات...", alert=True)
    
    backup_data = {
        "u_sessions": u_sessions,
        "avail_nums": avail_nums,
        "syyad_users": syyad_users,
        "syyad_conf": syyad_conf
    }
    
    backup_file_path = "syyad_backup.json"
    try:
        with open(backup_file_path, "w", encoding="utf-8") as f:
            json.dump(backup_data, f, indent=4, ensure_ascii=False)
        
        await client.send_file(
            event.chat_id,
            backup_file_path,
            caption=(
                f"📥 **فایل پشتیبان کامل اطلاعات ربات**\n\n"
                f"• تاریخ تهیه: `{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`\n"
                f"این فایل را به خوبی نگه دارید؛ زیرا شامل تمام اطلاعات، حساب‌ها، کاربران، نشست‌ها و شماره‌های ثبت شده است."
            ),
            parse_mode='markdown'
        )
    except Exception as e:
        await event.respond(f"❌ خطا در تهیه بکاپ: {str(e)}")
    finally:
        if os.path.exists(backup_file_path):
            os.remove(backup_file_path)

async def hndl_a_restore_db(event):
    async with client.conversation(event.sender_id, timeout=180) as conv:
        await conv.send_message(
            "📤 **بارگذاری فایل پشتیبان (بازیابی کل اطلاعات ربات)**\n\n"
            "لطفاً فایل `.json` را که قبلاً دریافت کرده‌اید ارسال کنید تا تمام اطلاعات و پیکربندی‌ها بازیابی شوند:",
            buttons=[[Button.inline("لغو", data='cancel_op')]]
        )
        
        resp = await conv.get_response()
        if resp.text == 'لغو':
            await conv.send_message("عملیات بازیابی لغو شد.", buttons=[[Button.inline("بازگشت به پنل مدیریت", data='main_admin_menu')]])
            return
        
        if not resp.document:
            await conv.send_message("❌ متاسفیم، هیچ فایل دیتابیس معتبری ارسال نشد.", buttons=[[Button.inline("بازگشت به پنل مدیریت", data='main_admin_menu')]])
            return
        
        await conv.send_message("⏳ در حال دانلود و پردازش فایل بکاپ...")
        
        temp_restore_path = "temp_restore.json"
        try:
            await client.download_media(resp.document, temp_restore_path)
            with open(temp_restore_path, "r", encoding="utf-8") as f:
                imported_data = json.load(f)
            
            # بررسی صحت کلیدهای فایل پشتیبان
            required_keys = ["u_sessions", "avail_nums", "syyad_users", "syyad_conf"]
            if not all(k in imported_data for k in required_keys):
                await conv.send_message("❌ **فایل نامعتبر:** این فایل ساختار دیتابیس مورد نیاز ربات را ندارد.", buttons=[[Button.inline("بازگشت به پنل مدیریت", data='main_admin_menu')]])
                return
            
            # آپدیت تمام متغیرهای سراسری
            global u_sessions, avail_nums, syyad_users, syyad_conf
            u_sessions.clear()
            u_sessions.update(imported_data["u_sessions"])
            
            avail_nums.clear()
            avail_nums.update(imported_data["avail_nums"])
            
            syyad_users.clear()
            syyad_users.update(imported_data["syyad_users"])
            
            syyad_conf.clear()
            syyad_conf.update(imported_data["syyad_conf"])
            
            # ذخیره و بارگذاری مجدد فایل‌ها
            save_all()
            load_all()
            
            await conv.send_message(
                "✅ **تمام اطلاعات و دیتابیس با موفقیت بازیابی شد!**\n\n"
                "حساب‌ها، شماره‌های موجود، موجودی کاربران و تنظیمات ربات بدون هیچ مشکلی به روزرسانی شد.",
                buttons=[[Button.inline("بازگشت به پنل مدیریت", data='main_admin_menu')]]
            )
        except Exception as e:
            await conv.send_message(f"❌ خطایی در هنگام بازیابی رخ داد:\n`{str(e)}`", buttons=[[Button.inline("بازگشت به پنل مدیریت", data='main_admin_menu')]])
        finally:
            if os.path.exists(temp_restore_path):
                os.remove(temp_restore_path)


# --- مدیریت دسته‌بندی‌ها به همراه قیمت‌ها ---
async def hndl_a_manage_sections(event):
    sections = syyad_conf.get('sections', {})
    sec_text = "\n".join([f"- {s} ({p:,} تومان)" for s, p in sections.items()]) if sections else "در حال حاضر دسته‌بندی وجود ندارد."
    
    await event.edit(
        f"**🗂️ پنل مدیریت دسته‌بندی‌ها**\n\n"
        f"دسته‌بندی‌های فعلی و قیمت شماره در آن‌ها:\n{sec_text}",
        parse_mode='markdown',
        buttons=[
            [
                Button.inline('➕ افزودن دسته جدید', 'admin_add_section'),
                Button.inline('🗑️ حذف دسته‌بندی', 'admin_delete_section_menu')
            ],
            [
                Button.inline('بازگشت به بخش شماره‌ها', 'admin_numbers_section')
            ]
        ]
    )

# افزودن دسته‌بندی با ثبت قیمت مربوطه
async def hndl_a_add_section(event):
    async with client.conversation(event.sender_id, timeout=120) as conv:
        await conv.send_message("📝 لطفاً نام دسته جدید را ارسال کنید (مثلاً: ایران 🇮🇷 یا آمریکا):", buttons=[[Button.inline("لغو", data='cancel_op_sections')]])
        resp = await conv.get_response()
        if resp.text == 'لغو':
            await conv.send_message("افزودن دسته‌بندی لغو شد.", buttons=[[Button.inline("بازگشت به مدیریت دسته‌ها", data='admin_manage_sections')]])
            return
        
        sec_name = resp.text.strip()
        if sec_name in syyad_conf.get('sections', {}):
            await conv.send_message("⚠️ این دسته‌بندی از قبل وجود دارد!", buttons=[[Button.inline("بازگشت به مدیریت دسته‌ها", data='admin_manage_sections')]])
            return
            
        await conv.send_message(f"💰 لطفاً قیمت شماره برای دسته ({sec_name}) را به تومان ارسال کنید:", buttons=[[Button.inline("لغو", data='cancel_op_sections')]])
        price_resp = await conv.get_response()
        if price_resp.text == 'لغو':
            await conv.send_message("افزودن دسته‌بندی لغو شد.", buttons=[[Button.inline("بازگشت به مدیریت دسته‌ها", data='admin_manage_sections')]])
            return
            
        try:
            sec_price = int(price_resp.text.strip())
            if sec_price < 0: raise ValueError
        except ValueError:
            await conv.send_message("❌ قیمت نامعتبر است. قیمت باید یک عدد صحیح و مثبت باشد.", buttons=[[Button.inline("بازگشت به مدیریت دسته‌ها", data='admin_manage_sections')]])
            return
            
        syyad_conf['sections'][sec_name] = sec_price
        save_all()
        await conv.send_message(f"✅ دسته‌بندی `{sec_name}` با موفقیت اضافه و قیمت شماره‌ها در آن `{sec_price:,}` تومان تنظیم شد!", parse_mode='markdown', buttons=[[Button.inline("بازگشت به مدیریت دسته‌ها", data='admin_manage_sections')]])

async def hndl_a_del_sec_menu(event):
    sections = syyad_conf.get('sections', {})
    if not sections:
        await event.edit("در حال حاضر دسته‌بندی برای حذف وجود ندارد.", buttons=[[Button.inline("بازگشت به مدیریت دسته‌ها", data="admin_manage_sections")]])
        return

    buttons = []
    for sec in sections.keys():
        buttons.append([Button.inline(f"❌ حذف دسته‌بندی {sec}", data=f"admin_del_sec_execute:{sec}")])

    buttons.append([Button.inline("بازگشت", data="admin_manage_sections")])
    await event.edit("دسته‌بندی را که می‌خواهید به طور کامل حذف شود انتخاب کنید:", buttons=buttons)

async def hndl_a_del_sec_exec(event, sec):
    if sec in syyad_conf.get('sections', {}):
        del syyad_conf['sections'][sec]
        save_all()
        await event.answer(f"✅ دسته‌بندی `{sec}` با موفقیت حذف شد.", alert=True)
        await hndl_a_del_sec_menu(event)
    else:
        await event.answer("⚠️ دسته‌بندی یافت نشد.", alert=True)
        await hndl_a_del_sec_menu(event)

async def hndl_a_add(event):
    await event.edit('⏳ در حال شروع فرآیند افزودن شماره و اتصال آن...')
    new_acc, sale_details = await add_num(event)
    if new_acc and sale_details:
        u_sessions.update(new_acc)
        avail_nums.update(sale_details)
        save_all()
        for phone, info in new_acc.items():
            asyncio.create_task(init_acc(phone, info['api_id'], info['api_hash'], info['session_str']))
    else:
        await event.edit('⚠️ فرآیند افزودن شماره لغو شد یا با خطا مواجه شد.', buttons=[[Button.inline("بازگشت", data='admin_numbers_section')]])

async def hndl_a_view_num(event, phone):
    if phone in avail_nums:
        details = avail_nums[phone]
        status = details.get('status', 'N/A')
        emoji = "🟢" if status == 'available' else "🔴"
        txt = "موجود" if status == 'available' else f"فروخته شده به کاربر `{details.get('buyer_id', 'نامشخص')}`"

        message = (
            f"**🔍 جزئیات شماره:**\n\n"
            f"📞 شماره: `{phone}`\n"
            f"📂 دسته‌بندی: {details.get('section', 'دسته‌بندی نشده')}\n"
            f"💰 قیمت: `{details.get('price_points', 0):,}` تومان\n"
            f"{emoji} وضعیت: {txt}\n"
            f"👤 اضافه شده توسط: `{details.get('added_by', 'نامشخص')}`\n"
        )
        buttons = [[Button.inline("بازگشت به لیست شماره‌ها", data="view_added_numbers")]]
        await event.edit(message, parse_mode='markdown', buttons=buttons)
    else:
        await event.answer("شماره یافت نشد.", alert=True)
        await show_a_nums(event)

async def hndl_a_del_conf(event, phone):
    if phone in avail_nums:
        buttons = [
            [
                Button.inline("تایید حذف", data=f"delete_number_execute:{phone}"),
                Button.inline("لغو", data="delete_displayed_numbers")
            ]
        ]
        await event.edit(f"⚠️ آیا مطمئن هستید که می‌خواهید شماره `{phone}` را حذف کنید؟ تمام اطلاعات آن حذف خواهد شد.", buttons=buttons, parse_mode='markdown')
    else:
        await event.answer("شماره یافت نشد.", alert=True)
        await show_a_del(event)

async def hndl_a_del_exec(event, phone):
    if phone in avail_nums:
        if phone in u_clients:
            await u_clients[phone].disconnect()
            del u_clients[phone]

        del avail_nums[phone]
        if phone in u_sessions:
            del u_sessions[phone]
        save_all()
        await event.answer(f"✅ شماره `{phone}` با موفقیت حذف شد.", alert=True)
        await show_a_del(event)
    else:
        await event.answer("شماره یافت نشد.", alert=True)
        await show_a_del(event)

async def hndl_a_adm_sec(event):
    await event.edit(
        '**👥 مدیریت ادمین‌ها**', parse_mode='markdown',
        buttons=[
            [
                Button.inline('➕ ارتقاء به ادمین', 'admin_promote_admin'),
                Button.inline('➖ عزل ادمین', 'admin_demote_admin')
            ],
            [
                Button.inline('📋 مشاهده ادمین‌ها', 'admin_view_admins')
            ],
            [
                Button.inline('بازگشت', 'main_admin_menu')
            ]
        ]
    )

async def hndl_a_promo(event):
    async with client.conversation(event.sender_id, timeout=120) as conv:
        await conv.send_message("👤 شناسه کاربر (ID) را برای ارتقاء به ادمین ارسال کنید:", buttons=[[Button.inline("لغو", data='cancel_op')]])
        user_resp = await conv.get_response()
        if user_resp.text == 'لغو':
            await conv.send_message("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به بخش ادمین‌ها", data='admin_admins_section')]])
            return
        user_to_promo = user_resp.text.strip()
        if not user_to_promo.isdigit():
            await conv.send_message("❌ شناسه نامعتبر است.", buttons=[[Button.inline("بازگشت به بخش ادمین‌ها", data='admin_admins_section')]])
            return
        if user_to_promo in syyad_conf['admin_ids']:
            await conv.send_message("⚠️ این کاربر از قبل ادمین است.", buttons=[[Button.inline("بازگشت به بخش ادمین‌ها", data='admin_admins_section')]])
        else:
            syyad_conf['admin_ids'].append(user_to_promo)
            save_all()
            await conv.send_message(f"✅ کاربر `{user_to_promo}` با موفقیت به ادمین ارتقاء یافت.", buttons=[[Button.inline("بازگشت به بخش ادمین‌ها", data='admin_admins_section')]])

async def hndl_a_demote(event):
    async with client.conversation(event.sender_id, timeout=120) as conv:
        await conv.send_message("👤 شناسه کاربر (ID) را برای عزل از ادمینی ارسال کنید:", buttons=[[Button.inline("لغو", data='cancel_op')]])
        user_resp = await conv.get_response()
        if user_resp.text == 'لغو':
            await conv.send_message("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به بخش ادمین‌ها", data='admin_admins_section')]])
            return
        user_to_demote = user_resp.text.strip()
        if not user_to_demote.isdigit():
            await conv.send_message("❌ شناسه نامعتبر است.", buttons=[[Button.inline("بازگشت به بخش ادمین‌ها", data='admin_admins_section')]])
            return
        if user_to_demote not in syyad_conf['admin_ids']:
            await conv.send_message("⚠️ این کاربر اصلاً ادمین نیست.", buttons=[[Button.inline("بازگشت به بخش ادمین‌ها", data='admin_admins_section')]])
        elif user_to_demote == str(event.sender_id):
            await conv.send_message("❌ شما نمی‌توانید خودتان را عزل کنید.", buttons=[[Button.inline("بازگشت به بخش ادمین‌ها", data='admin_admins_section')]])
        else:
            syyad_conf['admin_ids'].remove(user_to_demote)
            save_all()
            await conv.send_message(f"✅ کاربر `{user_to_demote}` با موفقیت از ادمینی عزل شد.", buttons=[[Button.inline("بازگشت به بخش ادمین‌ها", data='admin_admins_section')]])

async def hndl_a_sale_sec(event):
    await event.edit(
        '**📊 مدیریت خرید و فروش**', parse_mode='markdown',
        buttons=[
            [
                Button.inline('📋 لیست شماره‌های فروخته شده', 'admin_view_sold_numbers'),
                Button.inline('📋 لیست شماره‌های موجود', 'admin_view_available_numbers')
            ],
            [
                Button.inline('بازگشت', 'main_admin_menu')
            ]
        ]
    )

async def hndl_a_sold(event):
    sold_nums = [num for num, details in avail_nums.items() if details.get('status') == 'sold']
    if not sold_nums:
        await event.edit("در حال حاضر هیچ شماره فروخته شده‌ای وجود ندارد.", buttons=[[Button.inline("بازگشت به بخش تراکنش‌ها", data="admin_sales_section")]])
        return

    lines = []
    for phone in sold_nums:
        details = avail_nums[phone]
        lines.append(
            f"📞 شماره: `{phone}`\n"
            f"📂 دسته‌بندی: {details.get('section', 'دسته‌بندی نشده')}\n"
            f"💰 قیمت: {details.get('price_points', 0):,} تومان\n"
            f"👤 خریدار: `{details.get('buyer_id', 'نامشخص')}`\n"
            f"--------------------"
        )
    await event.edit(
        "**لیست شماره‌های فروخته شده:**\n\n" + "\n".join(lines),
        buttons=[[Button.inline("بازگشت به بخش تراکنش‌ها", data="admin_sales_section")]],
        parse_mode='markdown'
    )

async def hndl_a_avail(event):
    avail_filter = [num for num, details in avail_nums.items() if details.get('status') == 'available']
    if not avail_filter:
        await event.edit("در حال حاضر هیچ شماره‌ای برای فروش موجود نیست.", buttons=[[Button.inline("بازگشت به بخش تراکنش‌ها", data="admin_sales_section")]])
        return

    lines = []
    for phone in avail_filter:
        details = avail_nums[phone]
        lines.append(
            f"📞 شماره: `{phone}`\n"
            f"📂 دسته‌بندی: {details.get('section', 'دسته‌بندی نشده')}\n"
            f"💰 قیمت: {details.get('price_points', 0):,} تومان\n"
            f"--------------------"
        )
    await event.edit(
        "**لیست شماره‌های موجود برای فروش:**\n\n" + "\n".join(lines),
        buttons=[[Button.inline("بازگشت به بخش تراکنش‌ها", data="admin_sales_section")]],
        parse_mode='markdown'
    )

# --- مدیریت موجودی و شارژ‌ها در پنل ادمین ---
async def hndl_a_bal_sec(event):
    rate = syyad_conf.get('star_to_toman_rate', 4000)
    message = (
        f"**💰 بخش تنظیمات شارژ و موجودی**\n\n"
        f"💵 **نرخ تبدیل فعلی ستاره:** `{rate:,}` تومان\n\n"
        f"می‌توانید از این قسمت قیمت ستاره را ویرایش کرده یا به طور دستی موجودی یک کاربر را افزایش دهید."
    )
    await event.edit(
        message, parse_mode='markdown',
        buttons=[
            [
                Button.inline('➕ افزایش دستی موجودی کاربر', 'admin_add_points'),
                Button.inline('⚙️ ویرایش قیمت ستاره', 'admin_edit_star_rate')
            ],
            [
                Button.inline('بازگشت به پنل مدیریت', 'main_admin_menu')
            ]
        ]
    )

async def hndl_a_add_pts(event):
    async with client.conversation(event.sender_id, timeout=120) as conv:
        await conv.send_message("👤 شناسه کاربر (ID) را برای افزایش موجودی ارسال کنید:", buttons=[[Button.inline("لغو", data='cancel_op')]])
        uid_resp = await conv.get_response()
        if uid_resp.text == 'لغو':
            await conv.send_message("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به مدیریت مالی", data='admin_balance_section')]])
            return
        target_uid = uid_resp.text.strip()
        if not target_uid.isdigit():
            await conv.send_message("❌ شناسه کاربر نامعتبر است.", buttons=[[Button.inline("بازگشت به مدیریت مالی", data='admin_balance_section')]])
            return

        await conv.send_message("💵 مبلغ شارژ را به تومان ارسال کنید:", buttons=[[Button.inline("لغو", data='cancel_op')]])
        pts_resp = await conv.get_response()
        if pts_resp.text == 'لغو':
            await conv.send_message("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به مدیریت مالی", data='admin_balance_section')]])
            return
        try:
            pts_amount = int(pts_resp.text.strip())
            if pts_amount <= 0: raise ValueError
        except ValueError:
            await conv.send_message("❌ مبلغ نامعتبر است.", buttons=[[Button.inline("بازگشت به مدیریت مالی", data='admin_balance_section')]])
            return

        user_bal = get_syyad_bal(target_uid)
        user_bal['points'] += pts_amount
        save_all()
        await conv.send_message(f"✅ مبلغ `{pts_amount:,}` تومان به حساب کاربر `{target_uid}` اضافه شد. موجودی فعلی او: `{user_bal['points']:,}` تومان.", buttons=[[Button.inline("بازگشت به مدیریت مالی", data='admin_balance_section')]])

# تغییر نرخ تبدیل هر ستاره به تومان توسط ادمین
async def hndl_a_edit_star_rate(event):
    async with client.conversation(event.sender_id, timeout=120) as conv:
        await conv.send_message(
            "💬 **هر ستاره معادل چند تومان باشد؟**\n\n"
            "لطفاً قیمت جدید را به تومان ارسال کنید (مثال: 4000):",
            buttons=[[Button.inline("لغو", data='cancel_op')]]
        )
        resp = await conv.get_response()
        if resp.text == 'لغو':
            await conv.send_message("ویرایش لغو شد.", buttons=[[Button.inline("بازگشت به بخش مدیریت مالی", data='admin_balance_section')]])
            return
        
        rate_text = resp.text.strip()
        if not rate_text.isdigit() or int(rate_text) <= 0:
            await conv.send_message("⚠️ لطفاً یک رقم معتبر و مثبت ارسال کنید.", buttons=[[Button.inline("بازگشت به بخش مدیریت مالی", data='admin_balance_section')]])
            return
        
        new_rate = int(rate_text)
        syyad_conf['star_to_toman_rate'] = new_rate
        save_all()
        
        await conv.send_message(f"✅ تنظیمات با موفقیت ذخیره شد!\nقیمت هر ستاره در حال حاضر: `{new_rate:,}` تومان.", buttons=[[Button.inline("بازگشت به بخش مدیریت مالی", data='admin_balance_section')]])

# بخش کنترل وضعیت تعمیرات / تعمیر و نگهداری ربات
async def hndl_a_maintenance_toggle(event):
    m_mode = syyad_conf.get('maintenance_mode', False)
    status_text = "🟢 فعال (ربات برای عموم بسته است)" if m_mode else "🔴 غیرفعال (ربات برای همه باز است)"
    
    message = (
        f"**🛠️ تنظیمات وضعیت تعمیرات ربات**\n\n"
        f"وضعیت فعلی: **{status_text}**\n\n"
        f"وقتی این وضعیت فعال باشد، کاربران عادی امکان استفاده از ربات را نخواهند داشت و فقط شما به عنوان ادمین می‌توانید از ربات و کنترل آن استفاده کنید."
    )
    buttons = [
        [Button.inline("🔄 تغییر وضعیت تعمیرات", 'admin_toggle_maintenance_action')],
        [Button.inline("بازگشت به پنل مدیریت", 'main_admin_menu')]
    ]
    await event.edit(message, parse_mode='markdown', buttons=buttons)

# فعال و غیرفعال‌سازی وضعیت تعمیرات
async def hndl_a_toggle_maintenance_action(event):
    curr_mode = syyad_conf.get('maintenance_mode', False)
    syyad_conf['maintenance_mode'] = not curr_mode
    save_all()
    
    new_status = "غیرفعال" if curr_mode else "فعال"
    await event.answer(f"وضعیت تعمیرات با موفقیت {new_status} شد!", alert=True)
    await hndl_a_maintenance_toggle(event)


# --- تنظیمات سیستم عضویت اجباری جدید ---
async def hndl_a_forced_sub_menu(event):
    enabled = syyad_conf.get('forced_sub_enabled', False)
    status_text = "🟢 فعال" if enabled else "🔴 غیرفعال"
    channels_count = len(syyad_conf.get('forced_sub_channels', {}))
    
    text = (
        f"**📢 تنظیمات سیستم عضویت اجباری**\n\n"
        f"• وضعیت سیستم: **{status_text}**\n"
        f"• تعداد کانال‌های ثبت شده: **{channels_count}** کانال\n\n"
        f"شما می‌توانید سیستم را فعال/غیرفعال کنید، کانال‌های عمومی جدید با آیدی یا کانال‌های خصوصی را با فوروارد یک پیام اضافه کنید تا عضویت بررسی شود."
    )
    
    toggle_btn_text = "🔴 غیرفعال‌سازی عضویت اجباری" if enabled else "🟢 فعال‌سازی عضویت اجباری"
    buttons = [
        [Button.inline(toggle_btn_text, data="admin_toggle_forced_sub")],
        [
            Button.inline("➕ افزودن کانال", data="admin_add_sub_channel"),
            Button.inline("🗑️ حذف کانال", data="admin_del_sub_channel_menu")
        ],
        [Button.inline("📋 مشاهده کانال‌های اضافه شده", data="admin_view_sub_channels")],
        [Button.inline("بازگشت به پنل مدیریت", data="main_admin_menu")]
    ]
    await event.edit(text, parse_mode='markdown', buttons=buttons)

async def hndl_a_toggle_forced_sub(event):
    curr = syyad_conf.get('forced_sub_enabled', False)
    syyad_conf['forced_sub_enabled'] = not curr
    save_all()
    await event.answer("وضعیت سیستم عضویت اجباری تغییر یافت!", alert=True)
    await hndl_a_forced_sub_menu(event)

async def hndl_a_add_sub_channel(event):
    global BOT_ID
    async with client.conversation(event.sender_id, timeout=300) as conv:
        await conv.send_message(
            "📢 **افزودن کانال عضویت اجباری جدید**\n\n"
            "⚠️ **شرط بسیار مهم:** ابتدا باید ربات را در کانال مورد نظر ادمین (مدیر) کنید و سپس مشخصات را بفرستید!\n\n"
            "• **اگر کانال عمومی است:** آیدی کانال را ارسال کنید (مثال: `@username`) یا لینک آن را بفرستید.\n"
            "• **اگر کانال خصوصی است:** یک پیام از داخل آن کانال به اینجا **فوروارد (Forward)** کنید.",
            buttons=[[Button.inline("لغو", data="cancel_to_sub_menu")]]
        )
        
        resp = await conv.get_response()
        if resp.text == 'لغو':
            await conv.send_message("عملیات افزودن کانال لغو شد.", buttons=[[Button.inline("بازگشت به بخش تنظیمات", data="admin_forced_sub_menu")]])
            return

        chat_id = None
        invite_link = None
        title = None

        if resp.fwd_from:
            fwd = resp.fwd_from
            if fwd.from_id and hasattr(fwd.from_id, 'channel_id'):
                raw_channel_id = fwd.from_id.channel_id
                chat_id = int(f"-100{raw_channel_id}")
            elif fwd.saved_from_peer and hasattr(fwd.saved_from_peer, 'channel_id'):
                chat_id = int(f"-100{fwd.saved_from_peer.channel_id}")
            
            if chat_id:
                try:
                    chat_info = bot.get_chat(chat_id)
                    title = chat_info.title
                    
                    bot_member = bot.get_chat_member(chat_id, BOT_ID)
                    if bot_member.status not in ['administrator', 'creator']:
                        await conv.send_message("❌ **خطا در بررسی:** ربات در کانال خصوصی ادمین نیست. لطفاً ابتدا ربات را ادمین کرده و دسترسی‌های لازم را بدهید.", buttons=[[Button.inline("بازگشت به منوی عضویت اجباری", data="admin_forced_sub_menu")]])
                        return
                    
                    link_obj = bot.create_chat_invite_link(chat_id)
                    invite_link = link_obj.invite_link
                    
                except Exception as e:
                    await conv.send_message(f"❌ **خطا در بررسی کانال خصوصی:**\n`{str(e)}`\n\nمطمئن شوید ربات در کانال ادمین است و دسترسی ساخت لینک دعوت را دارد.", buttons=[[Button.inline("بازگشت", data="admin_forced_sub_menu")]])
                    return
            else:
                await conv.send_message("❌ نتوانستیم شناسه کانال را از پیام فوروارد شده تشخیص دهیم. مطمئن شوید پیام را درست فوروارد کرده‌اید.", buttons=[[Button.inline("بازگشت به منوی عضویت اجباری", data="admin_forced_sub_menu")]])
                return

        else:
            input_text = resp.text.strip()
            username = input_text
            if "t.me/" in username:
                username = username.split("t.me/")[-1].replace("@", "")
            else:
                username = username.replace("@", "")
            
            try:
                target_chat = f"@{username}"
                chat_info = bot.get_chat(target_chat)
                chat_id = chat_info.id
                title = chat_info.title
                invite_link = f"https://t.me/{username}"
                
                bot_member = bot.get_chat_member(chat_id, BOT_ID)
                if bot_member.status not in ['administrator', 'creator']:
                    await conv.send_message("❌ **خطا در بررسی:** ربات در این کانال عمومی ادمین نیست. لطفاً ربات را ارتقاء داده و دوباره تلاش کنید.", buttons=[[Button.inline("بازگشت به منوی عضویت اجباری", data="admin_forced_sub_menu")]])
                    return
                    
            except Exception as e:
                await conv.send_message(f"❌ **خطا در بررسی کانال عمومی:**\n`{str(e)}`\n\nمطمئن شوید آیدی کانال درست است و ربات در آن ادمین شده است.", buttons=[[Button.inline("بازگشت به منوی عضویت اجباری", data="admin_forced_sub_menu")]])
                return

        syyad_conf['forced_sub_channels'][str(chat_id)] = {
            'title': title,
            'invite_link': invite_link
        }
        save_all()
        
        await conv.send_message(
            f"✅ **کانال با موفقیت بررسی و ذخیره شد!**\n\n"
            f"• نام کانال: **{title}**\n"
            f"• شناسه (ID): `{chat_id}`\n"
            f"• لینک دعوت: {invite_link}",
            buttons=[[Button.inline("بازگشت به بخش عضویت اجباری", data="admin_forced_sub_menu")]],
            parse_mode='markdown'
        )

async def hndl_a_view_sub_channels(event):
    channels = syyad_conf.get('forced_sub_channels', {})
    if not channels:
        await event.edit("⚠️ در حال حاضر هیچ کانالی برای عضویت اجباری ثبت نشده است.", buttons=[[Button.inline("بازگشت", data="admin_forced_sub_menu")]])
        return
        
    lines = ["📋 **کانال‌های فعال عضویت اجباری:**\n"]
    for cid, info in channels.items():
        lines.append(
            f"• **{info.get('title')}**\n"
            f"  └ شناسه (ID): `{cid}`\n"
            f"  └ لینک: {info.get('invite_link')}\n"
        )
    
    await event.edit("\n".join(lines), parse_mode='markdown', buttons=[[Button.inline("بازگشت به بخش عضویت اجباری", data="admin_forced_sub_menu")]])

async def hndl_a_del_sub_channel_menu(event):
    channels = syyad_conf.get('forced_sub_channels', {})
    if not channels:
        await event.edit("⚠️ کانالی برای حذف وجود ندارد.", buttons=[[Button.inline("بازگشت به بخش عضویت اجباری", data="admin_forced_sub_menu")]])
        return
        
    buttons = []
    for cid, info in channels.items():
        buttons.append([Button.inline(f"❌ حذف کانال {info.get('title')}", data=f"admin_execute_del_sub:{cid}")])
        
    buttons.append([Button.inline("بازگشت", data="admin_forced_sub_menu")])
    await event.edit("🗑️ **کانالی را که می‌خواهید از سیستم عضویت اجباری حذف کنید انتخاب کنید:**", buttons=buttons)

async def hndl_a_execute_del_sub(event, cid):
    channels = syyad_conf.get('forced_sub_channels', {})
    if cid in channels:
        title = channels[cid].get('title')
        del channels[cid]
        syyad_conf['forced_sub_channels'] = channels
        save_all()
        await event.answer(f"✅ کانال '{title}' با موفقیت حذف شد!", alert=True)
        await hndl_a_del_sub_channel_menu(event)
    else:
        await event.answer("⚠️ کانال مورد نظر یافت نشد یا قبلاً حذف شده است.", alert=True)
        await hndl_a_del_sub_channel_menu(event)


# --- تنظیمات بخش دعوت از دوستان برای ادمین ---
async def hndl_a_referral_menu(event):
    enabled = syyad_conf.get('referral_enabled', False)
    status_text = "🟢 فعال" if enabled else "🔴 غیرفعال"
    reward = syyad_conf.get('referral_reward', 0)
    
    message = (
        f"**👥 تنظیمات سیستم دعوت از دوستان**\n\n"
        f"• وضعیت فعلی: **{status_text}**\n"
        f"• پاداش دعوت هر دوست: **`{reward:,}` تومان**\n\n"
        f"یکی از گزینه‌های زیر را برای کنترل این بخش انتخاب کنید:"
    )
    
    buttons = [
        [
            Button.inline("🟢 روشن", data="admin_referral_enable"),
            Button.inline("🔴 خاموش", data="admin_referral_disable")
        ],
        [Button.inline("بازگشت به پنل مدیریت", data="main_admin_menu")]
    ]
    await event.edit(message, parse_mode='markdown', buttons=buttons)

async def hndl_a_referral_disable(event):
    syyad_conf['referral_enabled'] = False
    save_all()
    await event.answer("✅ سیستم دعوت از دوستان با موفقیت غیرفعال شد!", alert=True)
    await hndl_a_referral_menu(event)

async def hndl_a_referral_enable(event):
    async with client.conversation(event.sender_id, timeout=120) as conv:
        await conv.send_message(
            "💰 **فعال‌سازی سیستم دعوت از دوستان**\n\n"
            "لطفاً مقدار پاداشی (به تومان) را که می‌خواهید برای دعوت هر دوست به حساب کاربر اضافه شود، ارسال کنید:",
            buttons=[[Button.inline("لغو", data='cancel_referral_setup')]]
        )
        
        resp = await conv.get_response()
        if resp.text == 'لغو':
            await conv.send_message("عملیات فعال‌سازی لغو شد.", buttons=[[Button.inline("بازگشت به تنظیمات دعوت", data='admin_referral_menu')]])
            return
        
        reward_text = resp.text.strip()
        if not reward_text.isdigit() or int(reward_text) < 0:
            await conv.send_message("❌ مقدار نامعتبر است. باید یک عدد صحیح و مثبت وارد کنید.", buttons=[[Button.inline("بازگشت به تنظیمات دعوت", data='admin_referral_menu')]])
            return
        
        reward_val = int(reward_text)
        syyad_conf['referral_enabled'] = True
        syyad_conf['referral_reward'] = reward_val
        save_all()
        
        await conv.send_message(
            f"✅ **سیستم دعوت از دوستان با موفقیت فعال شد!**\n\n"
            f"• میزان پاداش: `{reward_val:,}` تومان به ازای هر دوست.\n"
            f"• پاداش فقط زمانی تعلق می‌گیرد که دوست دعوت شده عضو کانال‌های اجباری شود.",
            buttons=[[Button.inline("بازگشت به پنل مدیریت", data='main_admin_menu')]]
        )


# --- بخش تایید و فاکتور خرید کاربر بدون نمایش اولیه شماره تلفن ---
async def hndl_u_sec_confirm(event, sec, uid):
    phone = next((p for p, d in avail_nums.items() if d.get('section') == sec and d.get('status') == 'available'), None)
    
    if not phone:
        await event.answer("⚠️ متاسفیم، در حال حاضر هیچ شماره‌ای در این دسته‌بندی موجود نیست.", alert=True)
        return

    details = avail_nums[phone]
    user_bal = get_syyad_bal(uid)
    price_toman = details.get('price_points', 0)

    message = (
        f"**🛒 تایید نهایی فاکتور خرید**\n\n"
        f"📂 دسته‌بندی انتخاب شده: `{sec}`\n"
        f"💰 قیمت شماره: `{price_toman:,}` تومان\n"
        f"💵 موجودی فعلی شما: `{user_bal['points']:,}` تومان\n\n"
        f"⚠️ پس از تایید و کسر هزینه، شماره فوراً برای شما نمایش داده می‌شود تا بتوانید فرآیند دریافت کد را آغاز کنید."
    )
    buttons = [
        [
            Button.inline("✅ بله، خرید و پرداخت", data=f"pay_with_points:{phone}:full"),
            Button.inline("❌ انصراف", data="user_buy_number_menu")
        ]
    ]
    await event.edit(message, parse_mode='markdown', buttons=buttons)


# کسر موجودی و نمایش شماره به کاربر بلافاصله پس از خرید
async def hndl_u_pay_pts(event, phone, pay_type, uid):
    async with purchase_lock:
        if phone not in avail_nums:
            await event.answer("⚠️ شماره مورد نظر دیگر در دسترس نیست.", alert=True)
            await show_u_ctry(event)
            return

        details = avail_nums[phone]
        if details.get('status') != 'available':
            await event.answer("⚠️ متاسفیم، این شماره همین الان توسط کاربر دیگری خریداری شد!", alert=True)
            await show_u_ctry(event)
            return

        user_bal = get_syyad_bal(uid)
        price_toman = details.get('price_points', 0)

        if user_bal['points'] >= price_toman:
            user_bal['points'] -= price_toman

            avail_nums[phone]['status'] = 'sold'
            avail_nums[phone]['buyer_id'] = uid
            code_reqs[phone] = event.sender_id

            save_all()
            await edit_post(phone)

            await event.edit(
                f"🎉 **خرید شما با موفقیت انجام شد!**\n\n"
                f"📞 **شماره اختصاصی شما:** `{phone}`\n\n"
                "لطفاً اکنون این شماره را در اپلیکیشن رسمی تلگرام وارد کنید.\n"
                "به محض ارسال درخواست، کد ورود (Login code) و رمز تایید دومرحله‌ای (در صورت وجود) به صورت خودکار در اینجا ارسال خواهد شد.",
                parse_mode='markdown'
            )
            
            try:
                await client.send_message(
                    int(syyad_conf['admin_ids'][0]),
                    f"🎉 **یک شماره جدید فروخته شد!**\n\n"
                    f"📞 شماره: `{phone}`\n"
                    f"📂 دسته‌بندی: `{details.get('section', 'نامشخص')}`\n"
                    f"👤 خریدار: `{uid}`\n"
                    f"💰 قیمت: `{price_toman:,}` تومان.",
                    parse_mode='markdown'
                )
            except Exception:
                pass
        else:
            await event.answer("❌ موجودی حساب شما برای خرید این شماره کافی نیست.", alert=True)
            await event.edit("⚠️ موجودی کافی نیست.", buttons=[
                [Button.inline("💰 افزایش موجودی", data='user_charge_points_menu')], 
                [Button.inline("بازگشت به انتخاب دسته‌بندی‌ها", data="user_buy_number_menu")]
            ])

@client.on(events.NewMessage(pattern='/start'))
async def hndl_start(event):
    uid = str(event.sender_id)
    if is_under_maintenance(uid):
        await event.respond("⚠️ ربات در حال حاضر در وضعیت تعمیرات قرار دارد. لطفاً بعداً تلاش کنید.")
        return

    # بررسی پارامتر لینک دعوت /start ref_12345
    msg_text = event.message.text or ""
    ref_match = re.search(r'/start ref_(\d+)', msg_text)
    if ref_match:
        referrer_id = ref_match.group(1)
        user_data = get_syyad_bal(uid)
        
        if referrer_id != uid and not user_data.get('referral_rewarded') and not user_data.get('referred_by'):
            user_data['referred_by'] = referrer_id
            save_all()

    # بررسی عضویت اجباری جدید
    is_sub, unsub = check_user_subscriptions(event.sender_id)
    if not is_sub:
        await send_force_sub_msg(event, unsub)
        return

    # اعمال و ثبت پاداش معرفی پس از بررسی عضویت در کانال‌ها
    await check_and_apply_referral(event.sender_id)

    get_syyad_bal(uid)
    await show_u_main(event)

@client.on(events.CallbackQuery)
async def hndl_cb(event):
    uid = str(event.sender_id)
    data = event.data.decode()

    # بررسی وضعیت تعمیرات ربات
    if is_under_maintenance(uid):
        await event.answer("⚠️ ربات در حال حاضر در وضعیت تعمیرات است.", alert=True)
        return

    if data == 'dummy_sep':
        await event.answer()
        return

    # بررسی دکمه عضویت اجباری
    if data == "check_sub":
        is_sub, unsub = check_user_subscriptions(event.sender_id)
        if is_sub:
            await check_and_apply_referral(event.sender_id)
            await event.answer("✅ عضویت شما تایید شد! خیلی ممنون.", alert=True)
            await show_u_main(event)
        else:
            await event.answer("❌ هنوز در تمام کانال‌ها عضو نشده‌اید!", alert=True)
            await send_force_sub_msg(event, unsub)
        return

    # ممانعت از زدن دکمه‌ها در صورت عدم عضویت
    is_sub, unsub = check_user_subscriptions(event.sender_id)
    if not is_sub:
        await event.answer("⚠️ برای استفاده از ربات، ابتدا باید در کانال‌ها عضو شوید!", alert=True)
        await send_force_sub_msg(event, unsub)
        return

    # پردازش کلیک‌های ادمین
    if is_adm(uid):
        if data == 'main_admin_menu': await hndl_a_main(event)
        elif data == 'admin_numbers_section': await hndl_a_nums(event)
        elif data == 'add_new_number':
            if not syyad_conf.get('sections'):
                await event.edit("⚠️ ابتدا باید حداقل یک دسته‌بندی از بخش '🗂️ مدیریت دسته‌بندی‌ها' بسازید!", buttons=[[Button.inline("بازگشت به بخش شماره‌ها", data="admin_numbers_section")]])
            else:
                await hndl_a_add(event)
        elif data == 'view_added_numbers': await show_a_nums(event)
        elif data.startswith('view_specific_number:'): await hndl_a_view_num(event, data.split(':', 1)[1])
        elif data == 'delete_displayed_numbers': await show_a_del(event)
        elif data.startswith('delete_number_confirm:'): await hndl_a_del_conf(event, data.split(':', 1)[1])
        elif data.startswith('delete_number_execute:'): await hndl_a_del_exec(event, data.split(':', 1)[1])
        elif data == 'admin_admins_section': await hndl_a_adm_sec(event)
        elif data == 'admin_promote_admin': await hndl_a_promo(event)
        elif data == 'admin_demote_admin': await hndl_a_demote(event)
        elif data == 'admin_view_admins': await show_a_list(event)
        elif data == 'admin_sales_section': await hndl_a_sale_sec(event)
        elif data == 'admin_view_sold_numbers': await hndl_a_sold(event)
        elif data == 'admin_view_available_numbers': await hndl_a_avail(event)
        elif data == 'admin_balance_section': await hndl_a_bal_sec(event)
        elif data == 'admin_add_points': await hndl_a_add_pts(event)
        elif data == 'admin_edit_star_rate': await hndl_a_edit_star_rate(event)
        elif data == 'admin_maintenance_toggle_menu': await hndl_a_maintenance_toggle(event)
        elif data == 'admin_toggle_maintenance_action': await hndl_a_toggle_maintenance_action(event)
        elif data == 'admin_manage_sections': await hndl_a_manage_sections(event)
        elif data == 'admin_add_section': await hndl_a_add_section(event)
        elif data == 'admin_delete_section_menu': await hndl_a_del_sec_menu(event)
        elif data.startswith('admin_del_sec_execute:'): await hndl_a_del_sec_exec(event, data.split(':', 1)[1])
        
        # بخش کنترل عضویت اجباری
        elif data == 'admin_forced_sub_menu': await hndl_a_forced_sub_menu(event)
        elif data == 'admin_toggle_forced_sub': await hndl_a_toggle_forced_sub(event)
        elif data == 'admin_add_sub_channel': await hndl_a_add_sub_channel(event)
        elif data == 'admin_view_sub_channels': await hndl_a_view_sub_channels(event)
        elif data == 'admin_del_sub_channel_menu': await hndl_a_del_sub_channel_menu(event)
        elif data.startswith('admin_execute_del_sub:'): await hndl_a_execute_del_sub(event, data.split(':', 1)[1])
        
        # کنترل سیستم دعوت از دوستان
        elif data == 'admin_referral_menu': await hndl_a_referral_menu(event)
        elif data == 'admin_referral_enable': await hndl_a_referral_enable(event)
        elif data == 'admin_referral_disable': await hndl_a_referral_disable(event)
        elif data == 'cancel_referral_setup':
            await event.edit("عملیات فعال‌سازی لغو شد.", buttons=[[Button.inline("بازگشت به تنظیمات دعوت", data='admin_referral_menu')]])

        # تنظیمات پرداخت و پشتیبان‌گیری دیتابیس
        elif data == 'admin_payment_info_menu': await hndl_a_payment_info_menu(event)
        elif data == 'admin_edit_card_holder': await hndl_a_edit_card_holder(event)
        elif data == 'admin_edit_card_number': await hndl_a_edit_card_number(event)
        elif data == 'admin_backup_db': await hndl_a_backup_db(event)
        elif data == 'admin_restore_db': await hndl_a_restore_db(event)
        elif data == 'cancel_to_payment_menu':
            await event.edit("ویرایش لغو شد.", buttons=[[Button.inline("بازگشت به تنظیمات پرداخت", data='admin_payment_info_menu')]])

        # پردازش رد یا تایید درخواست شارژ دستی از سمت ادمین
        elif data.startswith('admin_approve_dep:'):
            _, target_uid, amount_str = data.split(':')
            amount = int(amount_str)
            
            user_bal = get_syyad_bal(target_uid)
            user_bal['points'] = user_bal.get('points', 0) + amount
            save_all()
            
            try:
                await client.send_message(
                    int(target_uid), 
                    f"✅ **حساب شما با موفقیت شارژ شد!**\n\nمبلغ `{amount:,}` تومان به موجودی شما افزوده شد."
                )
            except Exception:
                pass
                
            await event.edit(f"✅ **واریز مورد نظر تایید و اعمال شد!**\n\nکاربر: `{target_uid}`\nمبلغ افزوده شده: `{amount:,}` تومان.")
            await event.answer("واریز با موفقیت تایید شد!", alert=True)
            
        elif data.startswith('admin_reject_dep:'):
            _, target_uid = data.split(':')
            
            try:
                await client.send_message(
                    int(target_uid), 
                    f"❌ **درخواست افزایش موجودی شما رد شد.**\n\nلطفاً فیش واریزی خود را بررسی کنید یا در صورت بروز مشکل با پشتیبانی در ارتباط باشید."
                )
            except Exception:
                pass
                
            await event.edit(f"❌ **درخواست واریز رد شد.**\n\nکاربر: `{target_uid}`.")
            await event.answer("درخواست واریز رد شد.", alert=True)

        elif data == 'cancel_to_sub_menu':
            await event.edit("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به بخش عضویت اجباری", data='admin_forced_sub_menu')]])
        elif data == 'cancel_op_sections':
            await event.edit("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به مدیریت دسته‌بندی‌ها", data='admin_manage_sections')]])
        elif data == 'cancel_op': 
            await event.edit("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به پنل مدیریت", data='main_admin_menu')]])
    
    # پردازش کلیک‌های کاربران عادی
    if data == 'user_main_menu': await show_u_main(event)
    elif data == 'user_buy_number_menu': await show_u_ctry(event)
    elif data.startswith('confirm_sec_buy:'): await hndl_u_sec_confirm(event, data.split(':', 1)[1], uid)
    elif data.startswith('pay_with_points:'): await hndl_u_pay_pts(event, *data.split(':', 2)[1:], uid)
    elif data == 'user_charge_points_menu': await show_u_chrg(event)
    elif data == 'user_charge_by_stars_flow': await hndl_u_star_flow(event)
    elif data == 'user_charge_by_toman_flow': await hndl_u_toman_flow(event)
    
    # کپی کردن خودکار اطلاعات کارت و مبلغ به ریال
    elif data.startswith('copy_text:'):
        copied_val = data.split(':', 1)[1]
        await event.answer(f"{copied_val}", alert=True)
        
    elif data == 'user_invite_friends_menu': await show_u_invite_menu(event)
    elif data == 'cancel_op' and not is_adm(uid):
        await event.edit("عملیات لغو شد.", buttons=[[Button.inline("بازگشت به منوی اصلی", data='user_main_menu')]])

@bot.pre_checkout_query_handler(func=lambda query: True)
def hndl_pre_cq(pre_cq):
    bot.answer_pre_checkout_query(pre_cq.id, ok=True)

@bot.message_handler(content_types=['successful_payment'])
def hndl_paid(paid_msg):
    uid = str(paid_msg.chat.id)
    syyad_payload = paid_msg.successful_payment.invoice_payload

    if syyad_payload.startswith("new_charge_stars:"):
        _, stars_str, toman_str = syyad_payload.split(':')
        stars_paid = int(stars_str)
        toman_added = int(toman_str)

        user_bal = get_syyad_bal(uid)
        user_bal['points'] += toman_added
        save_all()

        bot.send_message(uid, f"✅ **حساب شما با موفقیت شارژ شد!**\n\n"
                              f"📥 تعداد ستاره‌های پرداختی: `{stars_paid}` ستاره\n"
                              f"💵 موجودی اضافه شده: `{toman_added:,}` تومان\n"
                              f"💰 کل موجودی فعلی شما: `{user_bal['points']:,}` تومان.")
        
        try:
            bot.send_message(int(syyad_conf['admin_ids'][0]), 
                             f"🌟 **گزارش شارژ موفقیت‌آمیز با ستاره:**\n\n"
                             f"👤 کاربر: `{uid}`\n"
                             f"📥 تعداد ستاره‌های پرداخت شده: `{stars_paid}` ستاره\n"
                             f"💵 معادل تومان اضافه شده: `{toman_added:,}` تومان.")
        except Exception:
            pass
    else:
        bot.send_message(uid, "✅ پرداخت با موفقیت انجام شد، اما هدف تراکنش مشخص نیست.")

async def run_syyad_app():
    global BOT_ID
    load_all()

    bot_info = bot.get_me()
    BOT_ID = bot_info.id

    await client.start(bot_token=BOT_TOKEN)
    await run_accs()

    poll_thread = threading.Thread(target=run_poll, daemon=True)
    poll_thread.start()

    await client.run_until_disconnected()

if __name__ == '__main__':
    try:
        asyncio.run(run_syyad_app())
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        save_all()
