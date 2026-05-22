# Kaggle Submission Checklist — NoteMinds (Gemma 4 Impact Challenge)

Трек: **Digital Equity & Inclusivity**

## 1. Модель Gemma (нужно перенести руками)
- [ ] Скопировать `gemma-4-E2B-it-Q4_K_M.gguf` (3.1 GB) из
      `C:\Users\iwtlf\Desktop\kaggle\noteminds\models\`
      в `C:\Users\iwtlf\Desktop\kaggle submission\noteminds\models\`
      **только если планируешь локально тестировать** перед пушем.
      В сам публичный репозиторий модель класть НЕ нужно — GitHub отрежет.

## 2. Видео (≤ 3 минуты, публичное на YouTube)
- [ ] Записать demo: загрузка заметок → ask-агент с function calling → граф → квиз → privacy/offline
- [ ] Залить на YouTube как **Public** (не Unlisted)
- [ ] Скопировать ссылку → вставить в Writeup → Media Gallery
- [ ] Продублировать ссылку в `KAGGLE_WRITEUP.md` (раздел Video)

## 3. Публичный код-репозиторий
- [ ] Создать публичный GitHub репо `noteminds`
- [ ] Из этой папки:
      ```powershell
      cd "C:\Users\iwtlf\Desktop\kaggle submission\noteminds"
      git init
      git add .
      git commit -m "Initial submission: NoteMinds for Gemma 4 Impact Challenge"
      git branch -M main
      git remote add origin https://github.com/<username>/noteminds.git
      git push -u origin main
      ```
- [ ] Проверить: репо открывается без логина, README рендерится
- [ ] Вставить ссылку в Writeup → Project Links

## 4. Live Demo (URL или файлы)
Выбрать один вариант:
- [ ] **HuggingFace Space** (рекомендую — Gradio + бесплатный GPU tier)
- [ ] **Kaggle Notebook** (использовать `noteminds_submission.ipynb` как основу)
- [ ] **Файлы**: приложить .py + инструкцию в Writeup → Attachments → Files

## 5. Media Gallery
- [ ] **Cover image** (обязательно для submit) — лучший скрин из `screenshots/`
      или сделать новый красивый
- [ ] Опционально 2–4 дополнительных скриншота фич

## 6. Kaggle Writeup
- [ ] Открыть [KAGGLE_WRITEUP.md](KAGGLE_WRITEUP.md), проверить ≤ 1500 слов
- [ ] На kaggle.com нажать "New Writeup" в челлендже
- [ ] Title + Subtitle + Track = **Digital Equity & Inclusivity**
- [ ] Вставить содержимое writeup-а
- [ ] Аттачить: Video / Code Repo / Live Demo / Media (cover)
- [ ] Нажать **Submit** (можно ре-сабмитить до дедлайна)

## Финальная проверка перед сабмитом
- [ ] Все 4 ссылки работают без логина (видео / репо / демо / cover)
- [ ] Writeup сохранён (есть кнопка "Submit" в правом верхнем углу)
- [ ] Один Writeup на команду — никаких черновиков
