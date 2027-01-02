# 40 - Group chats for people and assistants

*[Tiếng Việt](../40-nhom-chat.md) · **English***

A group chat is where a team writes to each other and calls AI assistants in the same place. Everybody sees the question and the answer, so nothing has to be copied from a private chat.

Turn on [ThinkOS Business](39-thinkos-business.md) and invite people first. If you are the only person on your ThinkOS, the Teams page is as it was.

| Who | Where |
|---|---|
| **Owner** | **AI team > Teams**. Pick the brain of the group at the top first |
| **Manager, Member** | **Groups** in the menu. It shows when they are in a group or may make one |

## 1. Making a group

A **manager** makes groups for a team they run:

1. Open **Groups**, press **New group** and give it a name.
2. Pick the team and the brain. Assistants in the group read only this brain, and it cannot be changed later.
3. Pick people of the team and assistants, then press **New group**. A group without any assistant is fine too.

Everybody who was added gets a notice. The owner gets one too when a manager makes a group. Later the manager presses the info button at the top of the group to rename it, add or take out people and assistants, or archive it.

The **owner** can add people to any team on the Teams page:

1. Open the team, choose the **Info** tab and go to **People in the group**.
2. Press **Add a person** and pick one. The list holds only people who were granted the group's brain. If it is empty, grant it to them in **Settings > Staff**. A group made by a manager takes only people of that team.
3. Read what will stop (section 6), then press **Add to the group**.

When two people have the same name, ThinkOS shows their id next to it. That id is also their sign-in name.

## 2. Calling an assistant

Type **@**, pick an assistant from the list and write your question. With people in the group, assistants answer only when called by name. @ calls people too: they get a notice in the bell, unless they muted the group.

- One message calls at most 3 assistants.
- While waiting, everybody sees who is being answered. The answer appears all at once, not word by word.
- An answer uses the model and the daily limit of **whoever asks**. When the owner asks, it uses the owner's model.
- The person who asked and the owner can press **Stop**.
- When an answer fails or is cut off, only the person who asked gets **Try again**, because it counts toward their limit. A restart of ThinkOS cuts off running answers, and they do not start again by themselves.

## 3. Who can read what

- People in the group read every message **from the moment they came in**, and nothing from before.
- **The owner can read every group.**
- An assistant reads at most the last 30 messages, and only since the newest person came in. So **adding a person makes the assistant forget what was said before** in the group.
- An assistant can look something up in a connection only when **everybody who is in the group** was granted that connection. If one person was not, the assistant says it cannot be done here and suggests a private chat. ThinkOS does not say who lacks access.
- Some answers read **"This answer is not for you"**. They used data or older messages from a time when you were not there, for example while your account was locked.
- A job with several steps that the owner gives to assistants runs with the owner's rights, and **everybody in the group can read the result**. Such a job does not read what the others wrote. To use their ideas, the owner writes them in their own words.

## 4. Why an assistant does less here than in a private chat

The assistant reads what everybody writes, and everybody reads its answer. If it could write or send, one person could word a message so that it acts with somebody else's rights. So in a group it only **reads**. These do not work here, use a private chat for them:

- Writing or changing files, sending messages, making orders, setting reminders, running workflows, giving background jobs.
- The command line, the browser, web search and opening web pages, the customer inbox, tools of plugins.
- Any tool that needs a web address.
- Botcake and Composio, an MCP or API you added by hand, and connections made with the owner's private key.
- Asking for the list of connections, and reading on in a result that is too long.
- Reading the documents attached to the group. Only the owner can send files and pictures in a group for now.
- The assistant's own memory and lessons.

Google Sheets and Search Console **can be read** in a group.

Two things about models and brains:

- **Grok** answers with text only in a group and cannot look anything up. So does **Antigravity**, and only when the owner asks.
- A group in a Sub Brain needs assistants of that brain. Assistants it takes over from its main brain do not answer there.

## 5. Limits

| Limit | Value |
|---|---|
| Answers running at once for one person | 2, private chats included. The next ones wait. For the owner only questions in groups count |
| Answers waiting in one group | 10 |
| Assistants called in one message | 3 |
| Time for one answer | 15 minutes |
| Groups made by managers | 50 people and 10 assistants in a group, 20 open groups for a team |

When an answer takes longer than 15 minutes, reaches the daily limit or is stopped, what was written so far is dropped, but **what it cost still counts** toward the limit of whoever asked.

## 6. When the first person comes into a group of the owner's

Before you add them, a box lists exactly what changes:

- Assistants stop answering by themselves and answer only when called by name.
- The department goal pauses and opens no new jobs.
- Answers being written or waiting are dropped. Press **Try again** if you still need them.
- Jobs you already gave run on to their end, and everybody in the group can read the result.

When the last person is taken out, the group is as it was before. Only the department goal stays paused: turn it on yourself in the **Team** tab.

## 7. Leaving a group, leaving a team, deleting a team

- **Taken out of the group, locked or let go:** that person can no longer open the group, and answers they were waiting for stop. Their old messages stay.
- **Left the team:** they can no longer open the groups of that team. A page they have open may still show old messages until their next click, but gets no new ones.
- **Team deleted:** only the owner can still open its groups. Open the group, choose the **Info** tab, then **Archive the group** or **Take off the team**. Once taken off, the group is the owner's and cannot be put back. Everybody still listed who can open the group's brain **gets back in, also people who left the team**. If you do not want that, take them out first.
- **The team cannot be found:** you also read this when ThinkOS cannot check right now, for example while ThinkOS Business is off. There is no Staff page then: turn it on again in **AI team > Plugins** first, then open **Settings > Staff**. If the team is still there, there is nothing to do.
- **Archived group:** everybody can still read it, nobody can write in it. Running answers stop at once. Only the owner can open it again.

**If you go back to an older ThinkOS version:** the old version does not know which team a group belongs to. Everybody still listed in the group who can open its brain then gets in, also people who left the team. Take them out of the group before you go back.

## When something is not right

| You see | What to do |
|---|---|
| The assistant stays silent | Type @ and pick its name from the list |
| The assistant says it cannot see the data | Ask in a private chat, or ask the owner to grant that connection to everybody in the group |
| "Many questions are waiting in this group" | Wait a moment, then send again |
| The owner does not see the group on the Teams page | Pick the brain of the group at the top |
| A manager has no button to make a group | The team needs a brain that the manager can open too |
| There is nobody to add | Grant them the group's brain. For a group of a team they must be in that team |
