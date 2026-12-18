---
name: picture-book
description: A short illustrated story book (a page of text and a picture per page) as a web page that opens in any browser. Use for "make a story/picture book/comic about…".
---

# Picture book

1. Plan: title, who it is for (age), number of pages (default 6), and one look for every picture
   (e.g. "soft watercolour, warm light"). Write down the main character's look in one fixed sentence
   (colours, clothes, size) and reuse it word for word in every picture prompt so they match.
2. Write the story: 2–4 short sentences a page, a clear start, problem and happy ending.
3. Make one picture per page with make_picture (shape "landscape"), each prompt = the fixed character
   sentence + what happens on that page + the shared look. No text inside the pictures.
4. If you can see (look_at), look at page 1 with each other page and ask whether the main character is
   the same (head shape, colours, clothes). Redo a page that does not match, with make_picture from_picture
   set to page 1's picture and a prompt that keeps the character and changes the scene. Also redo a page
   with broken hands or stray text. Without look_at, judge by the check results only.
5. Write `book.html`: one page per screen, picture on top, text below in a large friendly font, a cover
   with the title, Next/Back buttons and arrow keys. Pictures by relative path. No internet needed.
6. check_app book.html, fix any errors, then finish with book.html and the pictures.
