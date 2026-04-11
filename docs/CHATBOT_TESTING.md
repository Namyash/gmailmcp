# Chatbot Testing Guide

This document lists test questions for every feature of G-Assistant. Use these to verify the chatbot is working correctly after setup, after changes, or when contributing.

All tests assume you have at least a few emails in your Gmail inbox.

---

## READ EMAILS

### Fetch & List
```
show my latest emails
show my last 10 emails
get my recent emails
show unread emails
show starred emails
```

### Date-Based Queries
```
show emails from today
show emails from yesterday
show emails from last 3 days
show emails from last week
show emails from this week
show emails from this month
show emails from last month
show emails from April 2026
show emails from 10th April 2026
get emails from April 5
show emails from the last 7 days
show emails from the last 2 weeks
show emails from 2026-04-01 to 2026-04-10
```

### Sender-Based Queries
```
show emails from google
show emails from namya.vishal.shah.campus@gmail.com
find emails from amazon
get the latest email from flipkart
```

### Topic / Keyword Search
```
show emails about meeting
find emails about invoice
search for emails mentioning "deadline"
show emails related to project
```

### Single Email
```
show the 1st email
open the 2nd email
get the 3rd email details
show the latest email
```

### Thread
```
show thread for email ID 19d7b29b0b37942f
```

---

## SEND / COMPOSE

### Send Email
```
send an email to shahnamya60@gmail.com with subject as Test and body as Hello, this is a test email
send an email to john@example.com with subject Meeting Tomorrow and body Can we meet at 3pm?
```

### Draft Email
```
draft an email to jane@example.com with subject Follow Up and body Just checking in
draft an email to boss@company.com with subject Leave Request and body I would like to take leave on Monday
```

### Reply
```
reply to the 1st email saying "Thanks, got it!"
reply to the 2nd email with body "I will review and get back to you"
reply to the latest email with "Acknowledged."
```

### Reply-All
```
reply all to the 1st email saying "Thanks everyone"
reply-all to the 2nd email with body "Noted by all"
```

### Forward
```
forward the 1st email to shahnamya60@gmail.com
forward the 2nd email to john@example.com
```

### Schedule Email
```
schedule an email to shahnamya60@gmail.com with subject Reminder and body Don't forget the meeting at 2026-04-15 10:00
schedule an email to john@example.com with subject Hello and body This is scheduled at 2026-04-20 09:00
```

### Send with Attachment
Upload a file first using the upload button in the UI, then:
```
send this file to shahnamya60@gmail.com
send the uploaded file to john@example.com
```

---

## EMAIL ACTIONS

```
mark the 1st email as read
mark the 2nd email as unread
star the 1st email
unstar the 2nd email
archive the 3rd email
trash the 1st email
move the 2nd email to trash
restore the 1st email
```

---

## LABELS

```
list all labels
show my labels
create a label called Work
create a label called Newsletters
add label Work to the 1st email
add label Newsletters to the 2nd email
remove label Work from the 1st email
delete label Newsletters from the 2nd email
show emails with label Work
```

---

## AI ANALYSIS

Run these after fetching emails. The Nth email refers to what's visible in your inbox.

### Classification & Urgency
```
classify the 1st email
detect urgency of the 2nd email
check if the 3rd email requires any action
```

### Sentiment & Content
```
analyze the sentiment of the 1st email
analyze the tone of the 2nd email
extract tasks from the 2nd email
extract dates mentioned in the 1st email
extract contacts from the 3rd email
extract all links from the 1st email
```

### Summarisation
```
summarize the 1st email
summarize my inbox
summarize today's emails
give me a summary of the last 5 emails
```

### Reply Generation
```
draft a reply to the 2nd email
generate a follow-up for the 3rd email
auto reply to the 1st email
suggest a reply for the 2nd email
```

### Rewriting & Translation
```
rewrite the 1st email in a formal tone
rewrite the 2nd email in a casual tone
rewrite the 3rd email in a friendly tone
translate the 1st email to Spanish
translate the 2nd email to French
translate the 3rd email to Hindi
```

---

## ATTACHMENTS

```
get attachments from the 1st email
show attachments of the 2nd email
download the attachment from the 1st email
save the attachment to disk
save the attachment to data/downloads/myfile.pdf
```

After downloading, a blue **Download** button appears in the chat — click it to save to your browser downloads folder.

---

## REMINDERS

```
set a reminder for the 1st email in 30 minutes
set a reminder for the 2nd email in 2 hours
remind me about the 3rd email in 1 day
```

---

## ANALYTICS

```
who emails me most?
show my frequent contacts
email activity summary
how many unread emails do I have?
count emails by sender
show email audit history
show action history
```

---

## AUTOMATION

```
auto label my emails
auto archive promotions
set up auto reply rules
```

---

## CONTEXT FOLLOW-UPS

These test that the chatbot remembers context from earlier in the conversation:

```
[After fetching emails]
give me today's
show yesterday's
what about last week's
now show this month's

[After viewing an email]
summarize it
translate it to French
reply to it saying "Thank you"
forward it to john@example.com
```

---

## GENERAL KNOWLEDGE (Non-Email)

G-Assistant can also answer general questions:

```
what is machine learning?
explain transformers in AI
what is the difference between RAM and ROM?
who invented the internet?
what is Python?
explain how OAuth works
what is MCP (Model Context Protocol)?
```

---

## CALCULATOR & FILES

```
calculate 25 * 48 + 100
what is 15% of 2500?
list files in data/
read the file data/email_reminders.json
```

---

## EDGE CASES TO TEST

```
[Send without subject — should auto-fill]
send an email to test@example.com with body Hello there

[Fetch emails after a long gap in conversation]
show the 5th email
[Then immediately]
classify it
translate it to German

[Multiple recipients]
send to both john@example.com and jane@example.com with subject Test and body Hello

[Casual chat]
hi
how are you?
what can you do?
tell me about yourself
```

---

## Expected Behaviour Reference

| Action | Expected Result |
|---|---|
| "show emails from today" | Lists today's emails |
| "classify the 1st email" | Shows category (work/promo/personal etc.) |
| "download the attachment from the 1st email" | Shows "Downloaded" + blue Download button |
| "send this file to X" | Sends with the uploaded file actually attached |
| "draft a reply..." | Saves as draft, does NOT send |
| "schedule an email... at 2026-04-15 10:00" | Confirms scheduled, fires at that time |
| "what is transformers?" | Answers the question (not email-related deflection) |
| "reply all to 2nd email" | Replies to all recipients, not just sender |
