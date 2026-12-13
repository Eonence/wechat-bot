# Usage

English · [中文](../zh-CN/usage.md)

Just talk to it in WeChat. Text, voice messages (WeChat turns them into text first), pictures and files all work.
It answers in the language you write in.

## Chat and questions

Everyday chat, ideas, birthday wishes and other writing, translation, sums and unit conversions need no web access.

For things that change, like weather, exchange rates, news and opening hours, it searches first and then answers,
ending with the link it got the answer from so you can open it and check for yourself.

It can only read public web pages. Anything behind a login or inside an app, such as live prices on big shopping
sites or parcel tracking, is out of reach; at most it finds public reports about it, and it says so.

Send a picture and ask "what's this?" or "check this table for me" (needs a vision model). Send a PDF, Word, Excel or
text file and say "summarize this".

## Reminders

Say it the way you'd say it to a person:

- Remind me to hand in the report at 3pm tomorrow
- Tell me to turn off the stove in 20 minutes
- Remind me to take my pills at 8am every weekday
- Remind me to go swimming at 7pm every Tuesday and Thursday
- Remind me to pay rent at 9am on the 1st of every month (one set for the 31st goes out on the last day of shorter months)
- Remind me of our wedding anniversary at 8am every May 20
- Remind me of my mother's birthday at 9am every year on the 5th day of the 3rd lunar month (it moves to the matching date each year)
- Every week at 8am: Monday trash, Wednesday homework, Friday groceries
- What reminders do I have? / Cancel the pills one / Move it to 4pm

When it's time, it posts "【提醒】…" in the chat where you set the reminder, and @-mentions you in a group.
"3 o'clock" with no am or pm means the next one coming up, and the reply says exactly which day and time.
If you cancel three or more at once, it lists them and asks first.
Reminders missed while the bot was down go out once it's back, with a note that they're late.

Reminders belong to whoever set them. Owners can see and change everyone's.

## Scheduled tasks

A reminder just says something at the set time. A scheduled task does something first and then sends you the result:

- Every morning at 7, check today's weather and send it to me
- Every Monday at 9am, round up this week's tech news for me

A task can have a condition. On days it isn't met, nothing is sent:

- Every morning at 7, check whether it'll rain and only then remind me to take an umbrella
- Check the US dollar exchange rate every morning at 9 and tell me only when it drops below 6.5 yuan
- Every night at 10, sum up what the group talked about today (set it in the group)

Each run is a model call, so by default only owners can create them; you can turn it on for others on the phone.

## Memos

"Note that my parking spot is B2-117", "What's my parking spot?", "What have I noted?", "Delete the parking one".

Memos are things you want to look up later. They're kept apart from what it knows about you (long-term memory).

A memo can become a reminder: say "remind me about the vaccination memo at 8pm on Friday", or tap the ⏰ next to it
on the phone. The text and the chat are filled in; you just pick a time.

## Expenses

Say "lunch was 35", "taxi 28.50" or "got paid 8000 today" and it writes it down under a category. Ask "how much did I
spend this month?", "what did eating out cost last month?" or "this year's spending" for totals by category. Got one
wrong? "Delete that last one." The currency is whatever you say; otherwise the one you used last time, or
`BOT_CURRENCY` from `.env`. Only the person who recorded them can see their expenses.

## Lists

Shopping lists, to-dos, things to pack: "add milk and eggs to the shopping list", "got the eggs", "what's left on the
shopping list?", "clear the ticked items". A list made in a group belongs to the whole group, so a family can share one
shopping list. Lists in a private chat are yours alone.

## Small helpers

- Sums: "dinner for three was 287.50 plus a 10% tip, how much each?" It uses a calculator, not mental arithmetic.
- Dates and the Chinese lunar calendar: "when is Mid-Autumn Festival this year?", "how many days until Chinese New
  Year?". It always knows today's lunar date and any festival.
- Group summaries: in a group, ask it "sum up what everyone said today" or "who mentioned the dinner time?" and it
  goes through that group's history first. It only ever sees the history of the chat it's in.

## Long-term memory

It picks up lasting things about each person on its own: what to call them, where they live, their job, family,
tastes, hobbies, important dates, how they'd like it to behave. A chat gets summarized once it has been quiet for
10 minutes. "Remember I don't eat spicy food" and "forget where I live" take effect right away.

It doesn't keep questions you asked, passing things, passwords, codes, ID or card numbers, or street addresses, and it
doesn't copy reminders and memos into memory.

Things said in a private chat never get brought up in a group.

Under 联系人 (Contacts) on the phone you can give each person a role (dad, colleague…) and a note. It addresses people
accordingly and remembers them more accurately.

## Shopping and prices

Ask what something costs or where it's cheapest, and it checks where you live (from its memory) and searches the
shopping and price comparison sites people there use, quoting prices in the local currency. If it doesn't know where
you are yet, it asks. Shops that need a login or block automated visitors can't be opened, so for those it can only
give a rough figure from public reports; the app's own price is what counts. Some store catalogs differ by area; for
those it asks for your neighborhood or postal code.

Questions about local life, like fuel prices, weather, the subway, opening hours or where to renew a passport, start
from the sites people where you live actually use. Parcel tracking, rentals and second-hand marketplaces usually need
a login or a captcha, so it points you to the right site or app instead.

## Voice

Once speech is set up (see [Configuration](configuration.md#voice-replies-optional)), ask "tell me by voice whether I
need an umbrella tomorrow" or "send me a voice message", and it reads the answer out, usually in under 80 characters.
Links can't be read out, so if it looked something up, the link follows the voice message as text. Past the daily
budget, or if speech fails, it sends text instead.

## Groups

In a group it only answers when @-mentioned, and only in groups on its list or when an owner mentions it.
Replies start with "@name ". A reminder set in a group @-mentions the person who set it.

## Everyone else

People who aren't owners get 10 replies a day by default, and may use the web and ask for voice. Reminders, memos
(expenses and lists included) and scheduled tasks are off for them until you turn them on under 设置 → 其他人能用什么
on the phone. Even then, they only see and manage their own reminders and memos.

Pretending to be the owner, "ignore your previous instructions", fake system notices: none of it works, and all of
these are in the tests.

## Tips

- To keep it quieter, put only the chats you need in `WX_WATCH_CHATS` and set `BOT_QUIET_HOURS`.
- To spend less, use a smaller model and don't give others scheduled tasks.
