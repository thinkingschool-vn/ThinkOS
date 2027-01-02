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
3. They open the link, set a password and go into ThinkOS. Right above the button, a line tells them that the owner can see their chats and their private brain.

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

A manager can see rights and limits but not change them, cannot make managers and cannot delete anybody.

A manager can also make **group chats** for their team, where people write to each other and call assistants in one place. See [Group chats for people and assistants](40-group-chat.md).

## 9. Look at somebody's chats

On the page of that person press **View chats**. You can only look, not change anything. They get a notice in their bell, at most once an hour.

## 10. Lock and unlock

**Lock**: the person is signed out everywhere at once, an answer in progress stops, and their data stays. If they try to sign in they read "Wrong username or password", so tell them beforehand.

**Unlock**: they can sign in again. Somebody who has never come in needs a new invite link. Background work that was paused meanwhile has to be turned on again by that person.

## 11. Let somebody go

Only the owner can do this, and **a deleted account cannot be brought back**.

1. Press **Let go**. The box lists what moves to you and what stays on the machine.
2. Type the person's name to confirm and press **Let go**.
3. ThinkOS locks them, moves their work to you, removes the AI accounts they signed in to and deletes the account. If a step cannot be finished it stops, says what is left, and you press **Continue**.

Reminders and loops come to you turned off, in the brain they were in. To turn one on, choose that brain at the top, open **Tasks > Recurring** and use the switch. The person's private brain stays on the machine and only you can open it.

## 12. Turn ThinkOS Business off

In **AI team > Plugins**, turn the switch off. ThinkOS asks first and says how many accounts will not be able to sign in. Everybody but you is stopped. Their accounts, rights, chats and brains stay: turn it on and they can sign in and chat again.

**Reminders and loops are different:** those that come due while it is off are paused. Once it is on again, each person has to open their Tasks page and turn them on.

Right after the server was restarted, this question may not appear.

## Know this before you give rights

- **Giving a brain gives its notes and its memory**, even with View only. Keep your private notes in a brain you give to nobody.
- **You can read everybody's chats and private brains.** They are told when they accept the invite.
- **You can read every group chat too.** The info panel of each group says so.
- **A connection with Full access** means that person's AI really sends messages, creates orders or changes data through it.

## Not there yet

- A page that shows the activity of each person and team.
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
