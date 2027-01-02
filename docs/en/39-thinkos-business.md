# 39 - ThinkOS Business: several people on one ThinkOS

*[Tiếng Việt](../39-thinkos-business.md) · **English***

ThinkOS Business lets you invite other people into your ThinkOS. Each of them has an account of their own, sees and uses only what you give them, and has a daily spending limit.

It is a plugin that comes with ThinkOS and is **off by default**. As long as you do not turn it on, ThinkOS works as before.

| Role | What they can do |
|---|---|
| **Owner** | Everything. There is only one: the person who set ThinkOS up |
| **Manager** | What a Member can, and also invite Members into the teams they run, lock them and unlock them |
| **Member** | Use what they were given |

## Before you start

- **You need a password.** Without one, the Staff page says so and leads you to Settings.
- **People on other machines need an address to come in by.** If you open ThinkOS at `localhost` or `127.0.0.1`, an invite link works on that machine only, and the page tells you so. Follow [Branding and custom domains](15-branding-and-domains.md) to get a domain and HTTPS, open ThinkOS at that domain, and make the invite link then.

## 1. Turn it on

1. Open **AI team > Plugins**, choose **Off** and press **ThinkOS Business**.
2. Turn the switch on.
3. **Settings** now has a **Staff** tab, right after General. Only the owner and managers see it.

## 2. Choose the company brain

The first time you open **Staff**, you choose the brain that everybody you invite can read. **Make a new, empty brain** is the one to take: give it a name and press **Start**. You can also use a brain you have, but then everybody can read all its notes and memory.

Nobody can be invited before there is a company brain. To change it later, use the **Settings** tab.

## 3. Get an AI ready for everybody

The people you invite can use no AI until you give them one. An API key is the best way:

1. In **Settings > AI**, choose a provider, give the key a name and paste the key. Others see the name only, never the key.
2. Open the card of that provider and **press its model box once**, so that ThinkOS loads the list of models. Otherwise you see only a few built-in models when you give rights.

## 4. Make a team and give rights

What you give a team, everybody in it has. A person's rights are their own and those of all their teams together. The page of each person says where every right comes from.

1. Open the **Teams** tab, press **New team** and name it.
2. Press **Edit rights and limit**, choose, and press **Save**.

| Part | What you can choose |
|---|---|
| Brains | None, **View** or **Edit** |
| Connections | **Read only**, **Drafts** or **Full access**, for each connection |
| AI accounts and models | Which account they may use, with every model or only chosen ones |
| Background work | None, reminders, or reminders and loops |
| Chat channels of their own | Telegram, Zalo |
| Limit | As the common limit says, a number of USD a day, or no limit |

There is no right that forbids something. To take a right away, remove it where it was given. A change holds from that person's next question on.

## 5. Invite somebody

1. On the **People** tab press **Invite**. Type the name, choose the role and the teams. The sign-in name is suggested from the name and cannot be changed later.
2. Press **Create invite**, then **Copy** the link and send it to that person only. It is shown once and works for 7 days. Whoever opens it first sets the password.
3. They open the link, set a password and go into ThinkOS. Right above the button, the page tells them that the owner can see their chats and their private brain, and what the owner and managers see of their use of AI.

If the link is lost or has expired, press **New link** on the page of that person. If somebody who has come in before forgot their password, press **Reset password**.

Everybody has a **private brain** inside the company brain. They read and write it, you can open it too, and nobody else can. In their list of brains they see only this one, the company brain and the brains you gave them.

An invited person starts in the language of the person who invited them. They can change it at the bottom of the menu.

## 6. Spending limit

The limit is per person, in USD a day, and opens again at midnight by the clock of the machine. The number that counts is, in this order: the person's own limit, the highest limit among their teams, the **common limit** on the Settings tab. The common limit is 1 USD at first.

When little is left, the person gets a notice in their bell. When nothing is left:

- An answer in progress stops before its next step, keeps what was written and says why. New questions are refused.
- A reminder that needs AI waits, and runs by itself once there is money. Their Tasks page says why it waits.
- To let them go on at once, raise their limit.

What to know about this number:

- **It counts the money of API keys only.** Personal plans and models that run on the machine itself count as 0, so the limit does not stop them.
- **It is an estimate** from the price list in ThinkOS, not an invoice. When a provider does not say what was used, ThinkOS estimates it.
- **It can be passed a little:** by the cost of one model call for each answer in progress.
- **Models without a price** are refused to people with a limit. They are marked "No price yet" when you give rights.
- **Claude Code on an API key** cannot be used by people with a limit. Add that key to the Anthropic (API) card and give them that card.
- **Grok or Codex on a key set outside ThinkOS** (in the environment of the server) counts as 0. Do not use that if you need the limit.

## 7. Personal plans (Claude, ChatGPT, Grok)

**The better way:** everybody signs in with a plan of their own. They open **Settings > AI**, choose the card, press **Add an account** and then **Get a sign-in link**. Only they use that plan. The machine that runs ThinkOS must have that vendor's program installed. If you start a sign-in on the same card at that moment, theirs is cancelled and they do it again later.

**Sharing your plan with others** is possible in the rights, but you have to tick "I understand and share it anyway". Several people sharing one personal plan is outside the provider's ordinary use, and **the account may be locked**.

**Antigravity** cannot be used by staff, since the machine keeps one Google sign-in only.

Granting a Claude model by the name of its family, such as `opus`, gives the newest model of that family. A newer one may cost more.

In your own **Settings > AI** a tag on each account says who can use it: **Only you**, **3 people can use it**, or whose own it is.

## 8. What a manager does

To make somebody a manager, choose that role when you invite them, and the teams they run. For somebody who is there already, change the role on their page, then choose them on the page of the team.

A manager opens **Staff** and sees only the teams they run. They can:

- invite Members into those teams, until a team has 30 people. Your bell tells you each time;
- make a new link for somebody who has never come in. If that person has rights or a limit of their own, or is also in a team somebody else runs, only you can make it;
- lock and unlock a Member, if they run every team that person is in. Only you can unlock somebody you locked.

A manager can see rights and limits but not change them, cannot make managers and cannot delete anybody. The numbers of their teams are on the **Activity** tab, see section 9.

A manager can also make **group chats** for their team, where people write to each other and call assistants in one place. See [Group chats for people and assistants](40-group-chat.md).

## 9. See the activity of the teams

The **Activity** tab of the Staff page says how much each team uses AI and who needs help. Choose 7 or 30 days. Press a team to see its people, group chats and connections; press a person to open their page, which has the same numbers under **AI use**.

This page has numbers, names and days only; you alone also see the hour of the last use. There are no chat messages, no names of tasks and no data from connections. Using more AI does not mean doing better, so nobody is ranked.

| Number | What it means |
|---|---|
| **People using it** | Who had at least one AI turn, or wrote one message in a group chat, out of everybody in the team |
| **AI turns** | One time the AI works for that person. One question is one turn, however many steps the AI takes. One background job can be several turns |
| **Estimated cost** | The money of API keys, from the same price list as the limit. Turns on a personal plan are 0 and named separately. Turns of a model without a price are named separately too and not added yet |
| **Percent** | Against the same number of days right before. Not shown when there was nothing before, too little to compare with (under 5 turns or 0.01 USD), when the log is not long enough, or when a manager may not see a part of that time. "Over 10 times" means the number is now more than 10 times the one before |
| **Connections** | How often the AI called a connection, failed calls included. The list below splits them into reads, writes and failed calls |
| **Background work** | Tasks and loops as they are now, whatever the period: running, waiting, failed, waiting for an answer, loops that stopped by themselves after errors |
| **Last used** | When they last used AI or wrote in a group chat. "Not in the last 60 days" means the last time, if there was one, is longer ago |

**Who sees what**

- **You** see every team, the people in no team, and one line for everybody who left. The last use has its hour as well, unless it was a message in a group chat.
- **A manager** sees only the teams they run, and only days, never hours. When somebody who already had an account moves into the team, the manager sees their numbers from the next day on. A connection the team was not given shows only as "Uses other connections too", without its name or a number.
- **A Member** cannot open this page.

Somebody in several teams counts in full in each of them, work for other teams included. Your **Total** counts everybody once.

**Needs attention** lists at most 10 things, the heaviest first. The button on each line leads to where it is dealt with:

- today's limit is used up, or the limit was reached on 3 days or more of the period. Earlier days are held against the limit of now as well;
- background work that failed or waits for an answer, or a loop that stopped by itself after errors;
- a connection with 5 failed calls or more, when that is more than half of its calls;
- somebody invited more than 3 days ago who has not come in;
- somebody who came in 7 days ago or more and never used AI, or has not used it for 14 days.

People who are locked are not in this list.

**What to know about the limits**

- Today's numbers still change during the day, and can be about a minute late.
- The log of connections keeps only its newest part, about 5 to 10 MB. When it is not long enough for the period, the page says "Connections: only since ...". On a new install that is the day of the first call ever. When there is no log, the page says so too.
- "Could not be read" means that log has a problem. It is not a 0.
- Your own work, your chatbots and your background work are not here.
- **People who left** are not in the numbers of a team. Only you see their AI turns and cost, all in one line. Their messages and AI turns in a group chat stay in the numbers of that group for you, and not for a manager.

**Staff are told beforehand.** The invite page says what the owner and managers see. Those who had an account before get a notice in their bell. Until somebody could be told, their numbers are not shown, and ThinkOS tries again by itself. Somebody locked before they were told has no numbers here either, until they are unlocked and told. A line under the table says how many there are.

## 10. Look at somebody's chats

On the page of that person press **View chats**. You can only look, not change anything. They get a notice in their bell, at most once an hour.

## 11. Lock and unlock

**Lock**: the person is signed out everywhere at once, an answer in progress stops, and their data stays. If they try to sign in they read "Wrong username or password", so tell them beforehand.

**Unlock**: they can sign in again. Somebody who has never come in needs a new invite link. Background work that was paused meanwhile has to be turned on again by that person.

## 12. Let somebody go

Only the owner can do this, and **a deleted account cannot be brought back**.

1. Press **Let go**. The box lists what moves to you and what stays on the machine.
2. Type the person's name to confirm and press **Let go**.
3. ThinkOS locks them, moves their work to you, removes the AI accounts they signed in to and deletes the account. If a step cannot be finished it stops, says what is left, and you press **Continue**.

Reminders and loops come to you turned off, in the brain they were in. To turn one on, choose that brain at the top, open **Tasks > Recurring** and use the switch. The person's private brain stays on the machine and only you can open it.

## 13. Turn ThinkOS Business off

In **AI team > Plugins**, turn the switch off. ThinkOS asks first and says how many accounts will not be able to sign in. Everybody but you is stopped. Their accounts, rights, chats and brains stay: turn it on and they can sign in and chat again.

**Reminders and loops are different:** those that come due while it is off are paused. Once it is on again, each person has to open their Tasks page and turn them on.

Right after the server was restarted, this question may not appear.

## Know this before you give rights

- **Giving a brain gives its notes and its memory**, even with View only. Keep your private notes in a brain you give to nobody.
- **You can read everybody's chats and private brains.** They are told when they accept the invite.
- **You can read every group chat too.** The info panel of each group says so.
- **A connection with Full access** means that person's AI really sends messages, creates orders or changes data through it.

## Not there yet

- Sharing agents, workflows and skills with others.
- Staff running workflows themselves.

## When something is wrong

| What you see | What to do |
|---|---|
| A person reads "You may not use this AI model yet" | Give them or their team an AI account and at least one model |
| A person reads "You have used up today's limit" | Raise their limit, or wait until midnight |
| A model you want to give is missing | In **Settings > AI** open that card and press its model box, then come back to the rights |
| Somebody on another machine cannot open the invite link | Open ThinkOS at its domain and make a new link |
| A person reads "ThinkOS is paused for your account", "This account is paused" or "This account cannot chat right now" | ThinkOS Business is off, or their account is locked. If it is off, turn it on in AI team > Plugins. A page they have open goes on by itself within a minute |
| The Staff page says the file of staff and rights is damaged | Nobody but you can come in until it is repaired. Restore `.business_people.json` from one of the saved copies next to it, then press **Try again** |
