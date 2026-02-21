import asyncio
import random
from datetime import datetime
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from app.config import config
from keyboards.inline import *
from games.all_games import *
from database.storage import *
from handlers import admin, cryptobot

bot = Bot(token=config.token)
dp = Dispatcher(storage=MemoryStorage())
dp.include_router(admin.router)
dp.include_router(cryptobot.router)

class GS(StatesGroup):
    dice_type = State()
    dice_num = State()
    roulette_type = State()
    roulette_num = State()
    crash_mult = State()
    coinflip_choice = State()


def apply_win(user, bet, base_m):
    m = get_multiplier_bonus(user)
    win = int(bet * base_m * m)
    crit = False
    if get_crit_chance(user) > 0 and random.random() < get_crit_chance(user):
        win = int(win * get_crit_mult(user))
        crit = True
    user["coins"] += win
    user["total_wins"] += 1
    user["total_won"] += win
    add_win_streak(user)
    save_data()
    return win, crit


def apply_loss(user, bet):
    if has_god_mode(user):
        use_god_mode(user)
        user["coins"] += bet
        return True, False
    add_session_loss(user, bet)
    reset_win_streak(user)
    save_data()
    return False, user.get("reroll_count", 0) > 0


def buffs_text(user):
    b = []
    for bf, nm in [("luck", "🍀"), ("multiplier", "⚡"), ("crit", "⚔️"), ("streak", "🔥"), ("cashback", "💸"), ("jackpot", "🎰")]:
        if check_buff(user, bf):
            b.append(f"{nm} {int(get_buff_power(user, bf)*100)}% ({get_buff_remaining(user, bf)})")
    if user.get("reroll_count", 0) > 0: b.append(f"🔄 {user['reroll_count']}")
    if user.get("god_mode_games", 0) > 0: b.append(f"👑 {user['god_mode_games']} игр")
    return "\n".join(b) if b else "Нет"


@dp.message(CommandStart())
async def cmd_start(msg: Message):
    user = get_user(msg.from_user.id, msg.from_user.username)
    mark_user_unblocked(msg.from_user.id)
    if user["is_banned"]: return await msg.answer("❌ Бан!")
    vip = "👑 " if check_vip(user) else ""
    await msg.answer(f"🔥 <b>ERAFOX CASINO</b>\n\n{vip}🪙 {format_balance(user['coins'])} | 💎 {user.get('donate_coins', 0)} DC\n🔥 Стрик: {user.get('win_streak', 0)}\n\n💸 /pay @user сумма", reply_markup=main_menu(user["coins"]), parse_mode="HTML")


@dp.callback_query(F.data == "menu")
async def menu(cb: CallbackQuery):
    user = get_user(cb.from_user.id, cb.from_user.username)
    vip = "👑 " if check_vip(user) else ""
    await cb.message.edit_text(f"🔥 <b>МЕНЮ</b>\n\n{vip}🪙 {format_balance(user['coins'])} | 💎 {user.get('donate_coins', 0)} DC", reply_markup=main_menu(user["coins"]), parse_mode="HTML")


# ====== МАГАЗИН ======
@dp.callback_query(F.data == "shop")
async def shop(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    cb_amt = int(user.get("session_losses", 0) * get_cashback_rate(user))
    await cb.message.edit_text(f"🛒 <b>МАГАЗИН</b>\n\n🪙 {format_balance(user['coins'])} | 💎 {user.get('donate_coins', 0)} DC\n💸 Кешбек: {format_balance(cb_amt)}", reply_markup=shop_menu(), parse_mode="HTML")


@dp.callback_query(F.data == "shop:cashback")
async def shop_cb(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    if not check_buff(user, "cashback"): return await cb.answer("❌ Нужен Кешбек!", show_alert=True)
    amt = claim_cashback(user)
    if amt > 0:
        await cb.message.edit_text(f"💸 +{format_balance(amt)}!\n🪙 {format_balance(user['coins'])}", reply_markup=back_btn("shop"))
    else:
        await cb.answer("❌ Нечего возвращать!", show_alert=True)


@dp.callback_query(F.data == "shop:coins")
async def shop_coins(cb: CallbackQuery):
    await cb.message.edit_text("🪙 <b>БАФФЫ</b>\n\nВыбери уровень:", reply_markup=shop_levels(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("shop:level:"))
async def shop_lvl(cb: CallbackQuery):
    lvl = int(cb.data.split(":")[2])
    await cb.message.edit_text(f"⭐ <b>Уровень {lvl}</b>", reply_markup=shop_level_items(lvl), parse_mode="HTML")


@dp.callback_query(F.data.startswith("shop:buy:"))
async def shop_buy(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    iid = cb.data.split(":")[2]
    item = config.shop_buffs.get(iid)
    if not item: return await cb.answer("❌", show_alert=True)
    if user["coins"] < item["price"]: return await cb.answer(f"❌ Нужно {format_balance(item['price'])}", show_alert=True)
    user["coins"] -= item["price"]
    if item["buff"] == "reroll":
        user["reroll_count"] = user.get("reroll_count", 0) + int(item["power"])
    elif item["buff"] == "god":
        user["god_mode_games"] = user.get("god_mode_games", 0) + int(item["power"])
    else:
        add_buff(user, item["buff"], item["hours"], item["power"])
    save_data()
    await cb.message.edit_text(f"✅ {item['name']}!\n🪙 {format_balance(user['coins'])}", reply_markup=back_btn("shop"))


@dp.callback_query(F.data == "shop:donate")
async def shop_dc(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    await cb.message.edit_text(f"💎 <b>ДОНАТ</b>\n\n💎 {user.get('donate_coins', 0)} DC", reply_markup=shop_donate_menu(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("shop:dc_buy:"))
async def shop_dc_buy(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    iid = cb.data.split(":")[2]
    item = config.donate_buffs.get(iid)
    if not item: return await cb.answer("❌", show_alert=True)
    if user.get("donate_coins", 0) < item["price"]: return await cb.answer(f"❌ Нужно {item['price']} DC", show_alert=True)
    user["donate_coins"] -= item["price"]
    if item["buff"] == "god":
        user["god_mode_games"] = user.get("god_mode_games", 0) + int(item["power"])
    else:
        add_buff(user, item["buff"], item["hours"], item["power"])
    save_data()
    await cb.message.edit_text(f"✅ {item['name']}!\n💎 {user['donate_coins']} DC", reply_markup=back_btn("shop"))


@dp.callback_query(F.data == "shop:buy_dc")
async def shop_buy_dc(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    await cb.message.edit_text(f"💵 <b>Купить DC</b>\n🪙 {format_balance(user['coins'])}\n\n10M = 1 DC", reply_markup=buy_dc_menu(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("buy_dc:"))
async def buy_dc(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    amt = int(cb.data.split(":")[1])
    cost = amt * config.donate_rate
    if user["coins"] < cost: return await cb.answer(f"❌ Нужно {format_balance(cost)}", show_alert=True)
    user["coins"] -= cost
    user["donate_coins"] = user.get("donate_coins", 0) + amt
    save_data()
    await cb.message.edit_text(f"✅ +{amt} DC!\n💎 {user['donate_coins']} DC", reply_markup=back_btn("shop"))


@dp.callback_query(F.data == "shop:my_buffs")
async def my_buffs(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    await cb.message.edit_text(f"📦 <b>МОИ БАФФЫ</b>\n\n{buffs_text(user)}\n\n📊 Удача: +{int(get_luck_bonus(user)*100)}%\n⚡ Множ: x{get_multiplier_bonus(user):.2f}\n⚔️ Крит: {int(get_crit_chance(user)*100)}%\n💸 Кешбек: {int(get_cashback_rate(user)*100)}%", reply_markup=back_btn("shop"), parse_mode="HTML")


# ====== СЛОТЫ ======
@dp.callback_query(F.data == "game:slots")
async def slots_menu(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    await cb.message.edit_text(f"🎰 <b>СЛОТЫ</b>\n🪙 {format_balance(user['coins'])}", reply_markup=bet_menu("slots"), parse_mode="HTML")


@dp.callback_query(F.data.startswith("bet:slots:"))
async def play_slots(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    bet = int(cb.data.split(":")[2])
    if user["coins"] < bet: return await cb.answer("❌", show_alert=True)
    user["coins"] -= bet
    user["total_games"] += 1
    user["total_wagered"] += bet
    dice = await cb.message.answer_dice(emoji="🎰")
    await asyncio.sleep(3)
    r = SlotsGame.check_result(dice.dice.value, bet)
    if r.won:
        win, crit = apply_win(user, bet, r.multiplier)
        crit_t = "\n⚔️ КРИТ!" if crit else ""
        text = f"[ {' | '.join(r.symbols)} ]\n\n{r.description}{crit_t}\n🎉 +{format_balance(win)}"
        kb = play_again("slots")
    else:
        god, reroll = apply_loss(user, bet)
        if god:
            text = f"[ {' | '.join(r.symbols)} ]\n\n👑 Режим Бога!"
        else:
            text = f"[ {' | '.join(r.symbols)} ]\n\n😢 -{format_balance(bet)}"
        kb = play_again_reroll("slots", bet) if reroll else play_again("slots")
    await cb.message.answer(f"{text}\n🪙 {format_balance(user['coins'])}", reply_markup=kb)


@dp.callback_query(F.data.startswith("reroll:"))
async def reroll(cb: CallbackQuery):
    p = cb.data.split(":")
    g, bet = p[1], int(p[2])
    user = get_user(cb.from_user.id)
    if not use_reroll(user): return await cb.answer("❌", show_alert=True)
    user["coins"] += bet
    save_data()
    await cb.answer(f"🔄 Реролл! ({user.get('reroll_count', 0)} осталось)")
    cb.data = f"bet:{g}:{bet}"
    if g == "slots": await play_slots(cb)
    elif g == "dice": await play_dice(cb, None)


# ====== КУБИК ======
@dp.callback_query(F.data == "game:dice")
async def dice_menu_cb(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    await cb.message.edit_text(f"🎲 <b>КУБИК</b>\n🪙 {format_balance(user['coins'])}", reply_markup=dice_menu(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("dice:"))
async def dice_type(cb: CallbackQuery, state: FSMContext):
    t = cb.data.split(":")[1]
    await state.update_data(dice_type=t)
    if t in ["even", "odd"]:
        await cb.message.edit_text(f"🎲 x1.9", reply_markup=bet_menu(f"dice_{t}"))
    else:
        await cb.message.edit_text("🎲 Число:", reply_markup=dice_numbers(t))


@dp.callback_query(F.data.startswith("dice_num:"))
async def dice_num(cb: CallbackQuery, state: FSMContext):
    p = cb.data.split(":")
    t, n = p[1], int(p[2])
    await state.update_data(dice_type=t, dice_num=n)
    tm = {"exact": DiceBetType.EXACT, "more": DiceBetType.MORE_THAN, "less": DiceBetType.LESS_THAN}
    m = DiceGame.calculate_multiplier(tm[t], n)
    await cb.message.edit_text(f"🎲 x{m}", reply_markup=bet_menu(f"dice_{t}_{n}"))


@dp.callback_query(F.data.startswith("bet:dice"))
async def play_dice(cb: CallbackQuery, state: FSMContext):
    user = get_user(cb.from_user.id)
    bet = int(cb.data.split(":")[-1])
    if user["coins"] < bet: return await cb.answer("❌", show_alert=True)
    data = await state.get_data() if state else {}
    t = data.get("dice_type", "even")
    n = data.get("dice_num", 0)
    tm = {"exact": DiceBetType.EXACT, "more": DiceBetType.MORE_THAN, "less": DiceBetType.LESS_THAN, "even": DiceBetType.EVEN, "odd": DiceBetType.ODD}
    bt = tm.get(t, DiceBetType.EVEN)
    user["coins"] -= bet
    user["total_games"] += 1
    user["total_wagered"] += bet
    dice = await cb.message.answer_dice(emoji="🎲")
    await asyncio.sleep(2.5)
    r = dice.dice.value
    if DiceGame.check_win(r, bt, n):
        m = DiceGame.calculate_multiplier(bt, n)
        win, crit = apply_win(user, bet, m)
        text = f"🎲 {r}\n🎉 +{format_balance(win)}" + ("\n⚔️ КРИТ!" if crit else "")
        kb = play_again("dice")
    else:
        god, reroll = apply_loss(user, bet)
        text = f"🎲 {r}\n" + ("👑 Защита!" if god else f"😢 -{format_balance(bet)}")
        kb = play_again_reroll("dice", bet) if reroll else play_again("dice")
    await cb.message.answer(f"{text}\n🪙 {format_balance(user['coins'])}", reply_markup=kb)
    if state: await state.clear()


# ====== РУЛЕТКА ======
@dp.callback_query(F.data == "game:roulette")
async def roulette_menu_cb(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    await cb.message.edit_text(f"🎡 <b>РУЛЕТКА</b>\n🪙 {format_balance(user['coins'])}", reply_markup=roulette_menu(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("roulette:"))
async def roulette_type(cb: CallbackQuery, state: FSMContext):
    t = cb.data.split(":")[1]
    await state.update_data(roulette_type=t)
    if t == "number":
        await cb.message.edit_text("🎡 0-36:", reply_markup=roulette_numbers())
    else:
        await cb.message.edit_text(f"🎡 x1.9", reply_markup=bet_menu(f"roulette_{t}"))


@dp.callback_query(F.data.startswith("roulette_num:"))
async def roulette_num(cb: CallbackQuery, state: FSMContext):
    n = int(cb.data.split(":")[1])
    await state.update_data(roulette_num=n)
    await cb.message.edit_text(f"🎡 {n} x35", reply_markup=bet_menu(f"roulette_number_{n}"))


@dp.callback_query(F.data.startswith("bet:roulette"))
async def play_roulette(cb: CallbackQuery, state: FSMContext):
    user = get_user(cb.from_user.id)
    bet = int(cb.data.split(":")[-1])
    if user["coins"] < bet: return await cb.answer("❌", show_alert=True)
    data = await state.get_data() if state else {}
    t = data.get("roulette_type", "red")
    n = data.get("roulette_num", 0)
    tm = {"number": RouletteBetType.NUMBER, "red": RouletteBetType.RED, "black": RouletteBetType.BLACK, "even": RouletteBetType.EVEN, "odd": RouletteBetType.ODD}
    bt = tm.get(t, RouletteBetType.RED)
    user["coins"] -= bet
    user["total_games"] += 1
    user["total_wagered"] += bet
    await asyncio.sleep(2)
    r = RouletteGame.spin(bet, bt, n if bt == RouletteBetType.NUMBER else None)
    if r.won:
        win, crit = apply_win(user, bet, r.multiplier)
        text = f"🎡 {r.description}\n🎉 +{format_balance(win)}"
        kb = play_again("roulette")
    else:
        god, reroll = apply_loss(user, bet)
        text = f"🎡 {r.description}\n" + ("👑 Защита!" if god else f"😢 -{format_balance(bet)}")
        kb = play_again_reroll("roulette", bet) if reroll else play_again("roulette")
    await cb.message.answer(f"{text}\n🪙 {format_balance(user['coins'])}", reply_markup=kb)
    if state: await state.clear()


# ====== КРАШ ======
@dp.callback_query(F.data == "game:crash")
async def crash_menu_cb(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    await cb.message.edit_text(f"🚀 <b>КРАШ</b>\n🪙 {format_balance(user['coins'])}", reply_markup=crash_menu(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("crash:"))
async def crash_mult(cb: CallbackQuery, state: FSMContext):
    m = float(cb.data.split(":")[1])
    await state.update_data(crash_mult=m)
    await cb.message.edit_text(f"🚀 x{m}", reply_markup=bet_menu(f"crash_{m}"))


@dp.callback_query(F.data.startswith("bet:crash"))
async def play_crash(cb: CallbackQuery, state: FSMContext):
    user = get_user(cb.from_user.id)
    bet = int(cb.data.split(":")[-1])
    if user["coins"] < bet: return await cb.answer("❌", show_alert=True)
    data = await state.get_data() if state else {}
    cashout = data.get("crash_mult", 2.0)
    user["coins"] -= bet
    user["total_games"] += 1
    user["total_wagered"] += bet
    await asyncio.sleep(1.5)
    r = CrashGame.play(bet, cashout)
    if r.won:
        win, crit = apply_win(user, bet, cashout)
        text = f"🚀 x{r.multiplier}\n🎉 +{format_balance(win)}"
        kb = play_again("crash")
    else:
        god, reroll = apply_loss(user, bet)
        text = f"🚀 💥 x{r.multiplier}\n" + ("👑 Защита!" if god else f"😢 -{format_balance(bet)}")
        kb = play_again_reroll("crash", bet) if reroll else play_again("crash")
    await cb.message.answer(f"{text}\n🪙 {format_balance(user['coins'])}", reply_markup=kb)
    if state: await state.clear()


# ====== МОНЕТКА ======
@dp.callback_query(F.data == "game:coinflip")
async def coinflip_menu_cb(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    await cb.message.edit_text(f"🪙 <b>МОНЕТКА</b> x1.95\n🪙 {format_balance(user['coins'])}", reply_markup=coinflip_menu(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("coinflip:"))
async def coinflip_choice(cb: CallbackQuery, state: FSMContext):
    ch = cb.data.split(":")[1]
    await state.update_data(coinflip_choice=ch)
    await cb.message.edit_text(f"🪙 {'🦅 Орёл' if ch == 'heads' else '🪙 Решка'}", reply_markup=bet_menu(f"coinflip_{ch}"))


@dp.callback_query(F.data.startswith("bet:coinflip"))
async def play_coinflip(cb: CallbackQuery, state: FSMContext):
    user = get_user(cb.from_user.id)
    bet = int(cb.data.split(":")[-1])
    if user["coins"] < bet: return await cb.answer("❌", show_alert=True)
    data = await state.get_data() if state else {}
    ch = data.get("coinflip_choice", "heads")
    user["coins"] -= bet
    user["total_games"] += 1
    user["total_wagered"] += bet
    r = CoinflipGame.flip(bet, ch)
    e = "🦅" if r.result == "heads" else "🪙"
    if r.won:
        win, crit = apply_win(user, bet, 1.95)
        text = f"{e}\n🎉 +{format_balance(win)}"
        kb = play_again("coinflip")
    else:
        god, reroll = apply_loss(user, bet)
        text = f"{e}\n" + ("👑!" if god else f"😢 -{format_balance(bet)}")
        kb = play_again_reroll("coinflip", bet) if reroll else play_again("coinflip")
    await cb.message.answer(f"{text}\n🪙 {format_balance(user['coins'])}", reply_markup=kb)
    if state: await state.clear()


# ====== КОЛЕСО ======
@dp.callback_query(F.data == "game:wheel")
async def wheel_menu_cb(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    await cb.message.edit_text(f"🎡 <b>КОЛЕСО</b>\n🪙 {format_balance(user['coins'])}\n\n🟨x1.2 🟧x1.5 🟥x2 🟪x3 🟦x5 🟩x10 💎x50", reply_markup=bet_menu("wheel"), parse_mode="HTML")


@dp.callback_query(F.data.startswith("bet:wheel:"))
async def play_wheel(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    bet = int(cb.data.split(":")[2])
    if user["coins"] < bet: return await cb.answer("❌", show_alert=True)
    user["coins"] -= bet
    user["total_games"] += 1
    user["total_wagered"] += bet
    r = WheelGame.spin(bet)
    if r.won:
        win, crit = apply_win(user, bet, r.multiplier)
        text = f"🎡 {r.color} x{r.multiplier}\n🎉 +{format_balance(win)}"
    else:
        god, reroll = apply_loss(user, bet)
        text = f"🎡 ⬜\n" + ("👑!" if god else f"😢 -{format_balance(bet)}")
    await cb.message.answer(f"{text}\n🪙 {format_balance(user['coins'])}", reply_markup=play_again("wheel"))


# ====== СПОРТ ======
@dp.callback_query(F.data.startswith("game:basketball") | F.data.startswith("game:darts"))
async def sport_menu(cb: CallbackQuery):
    g = cb.data.split(":")[1]
    user = get_user(cb.from_user.id)
    e = "🏀" if g == "basketball" else "🎯"
    await cb.message.edit_text(f"{e} <b>{g.upper()}</b>\n🪙 {format_balance(user['coins'])}", reply_markup=bet_menu(g), parse_mode="HTML")


@dp.callback_query(F.data.startswith("bet:basketball:") | F.data.startswith("bet:darts:"))
async def play_sport(cb: CallbackQuery):
    p = cb.data.split(":")
    g, bet = p[1], int(p[2])
    user = get_user(cb.from_user.id)
    if user["coins"] < bet: return await cb.answer("❌", show_alert=True)
    e = "🏀" if g == "basketball" else "🎯"
    user["coins"] -= bet
    user["total_games"] += 1
    user["total_wagered"] += bet
    dice = await cb.message.answer_dice(emoji=e)
    await asyncio.sleep(3)
    r = dice.dice.value
    won = (r in [4, 5]) if g == "basketball" else (r == 6)
    m = 2.5 if g == "basketball" else 5.0
    if won:
        win, crit = apply_win(user, bet, m)
        text = f"{e} {r}\n🎉 +{format_balance(win)}"
    else:
        god, reroll = apply_loss(user, bet)
        text = f"{e} {r}\n" + ("👑!" if god else f"😢 -{format_balance(bet)}")
    await cb.message.answer(f"{text}\n🪙 {format_balance(user['coins'])}", reply_markup=play_again(g))


# ====== БОНУСЫ ======
@dp.callback_query(F.data == "bonuses")
async def bonuses(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    daily = can_claim_daily(user)
    mult = user.get("daily_multiplier", 1)
    await cb.message.edit_text(f"🎁 <b>БОНУСЫ</b>\n\n⏰ Дейли: {'✅' if daily else '⏳'} x{mult}\n💰 {format_balance(config.daily_bonus * mult)}", reply_markup=bonuses_menu(daily), parse_mode="HTML")


@dp.callback_query(F.data == "bonus:daily")
async def daily(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    if not can_claim_daily(user): return await cb.answer("⏳", show_alert=True)
    mult = user.get("daily_multiplier", 1)
    bonus = config.daily_bonus * mult
    user["coins"] += bonus
    user["last_daily"] = datetime.now()
    user["daily_multiplier"] = 1
    save_data()
    await cb.message.edit_text(f"🎁 +{format_balance(bonus)}!\n🪙 {format_balance(user['coins'])}", reply_markup=back_btn("bonuses"))


@dp.callback_query(F.data == "vip:menu")
async def vip_menu_cb(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    st = f"✅ ({get_vip_remaining(user)})" if check_vip(user) else "❌"
    await cb.message.edit_text(f"👑 <b>VIP</b>: {st}\n\n+50% к выигрышам", reply_markup=vip_menu(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("vip:buy:"))
async def buy_vip(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    k = cb.data.split(":")[2]
    v = config.vip_prices.get(k)
    if user["coins"] < v["price"]: return await cb.answer("❌", show_alert=True)
    user["coins"] -= v["price"]
    add_vip(user, v["days"])
    save_data()
    await cb.message.edit_text(f"👑 VIP +{v['name']}!", reply_markup=back_btn("bonuses"))


@dp.callback_query(F.data == "profile")
async def profile(cb: CallbackQuery):
    user = get_user(cb.from_user.id)
    wr = (user["total_wins"] / user["total_games"] * 100) if user["total_games"] > 0 else 0
    await cb.message.edit_text(f"👤 <b>ПРОФИЛЬ</b>\n\n🪙 {format_balance(user['coins'])} | 💎 {user.get('donate_coins', 0)} DC\n👑 VIP: {get_vip_remaining(user)}\n💵 ${user.get('total_donated', 0)}\n\n🎮 {user['total_games']} игр | {wr:.1f}% WR\n🔥 Стрик: {user.get('win_streak', 0)}\n\n📦 <b>Баффы:</b>\n{buffs_text(user)}", reply_markup=back_btn(), parse_mode="HTML")


@dp.callback_query(F.data == "top")
async def top(cb: CallbackQuery):
    su = sorted(users_db.items(), key=lambda x: x[1].get("coins", 0), reverse=True)[:10]
    text = "📊 <b>ТОП-10</b>\n\n"
    for i, (uid, u) in enumerate(su, 1):
        m = "🥇🥈🥉"[i-1] if i <= 3 else f"{i}."
        vip = "👑" if u.get("is_vip") else ""
        name = f"@{u.get('username')}" if u.get("username") else "?"
        text += f"{m} {vip}{name} — {format_balance(u.get('coins', 0))}\n"
    await cb.message.edit_text(text, reply_markup=back_btn(), parse_mode="HTML")


@dp.callback_query(F.data == "noop")
async def noop(cb: CallbackQuery): await cb.answer()


@dp.message(Command("pay"))
async def cmd_pay(msg: Message):
    user = get_user(msg.from_user.id, msg.from_user.username)
    args = msg.text.split()[1:]
    if len(args) < 2: return await msg.answer("💸 /pay @user сумма")
    target = args[0].lstrip("@")
    try: amount = int(args[1])
    except: return await msg.answer("❌")
    if amount < config.min_transfer: return await msg.answer(f"❌ Мин {config.min_transfer}")
    fee = int(amount * config.transfer_fee)
    if user["coins"] < amount + fee: return await msg.answer("❌ Мало")
    tid, tuser = get_user_by_username(target)
    if not tid: return await msg.answer("❌ Не найден")
    user["coins"] -= amount + fee
    tuser["coins"] += amount
    save_data()
    await msg.answer(f"✅ {format_balance(amount)} → @{target}")
    try: await bot.send_message(tid, f"💰 +{format_balance(amount)} от @{msg.from_user.username}")
    except: pass


async def main():
    print(f"🎰 CASINO | {len(users_db)} users")
    asyncio.create_task(cryptobot.check_payments_bg(bot))
    me = await bot.get_me()
    print(f"@{me.username}")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())