# manaase-content – עדכון תוכן יומי

פעם ביום GitHub Action מריץ שני סקריפטים ומעלה שני קבצים שהאפליקציה מורידה:

| קובץ | מה יש בו | נוצר על ידי |
| --- | --- | --- |
| `app-content.json` | מתכונים ופעילויות מה-Google Sheet | `build_content.py` |
| `feeds.json` | פעילויות דיגיטף ואטרקציות מקרמל | `build_feeds.py` |

אם הקבצים לא זמינים או ישנים, האפליקציה ממשיכה לעבוד כמו היום: תוכן מובנה ומשיכה ישירה מהאתרים.

## הקמה (פעם אחת)

1. **ריפו:** צרו ריפו **ציבורי** ב-GitHub בשם `manaase-content`, והעתיקו לשורש שלו את כל התוכן של התיקייה הזו, כולל `.github/workflows/daily.yml`.
2. **פרסום הגיליון:** ב-Google Sheets בחרו קובץ ← שיתוף ← פרסום באינטרנט. פרסמו כל לשונית בנפרד (`מתכונים` ואחר כך `פעילויות`) בפורמט **CSV**, והעתיקו את שני הקישורים.
3. **משתנים:** בריפו היכנסו ל-Settings ← Secrets and variables ← Actions ← לשונית **Variables**, וצרו שני משתנים:
   - `RECIPES_CSV_URL`: הקישור של לשונית המתכונים
   - `ACTIVITIES_CSV_URL`: הקישור של לשונית הפעילויות
4. **הרצה ראשונה:** בלשונית Actions בחרו "Daily content update" ← Run workflow, וודאו שנוצרו `app-content.json` ו-`feeds.json`.
5. **חיבור האפליקציה:** בקובץ `ContentFeed.swift` החליפו את `YOUR-GITHUB-USER` בשם המשתמש שלכם ב-GitHub, בשתי הכתובות (`url` ו-`feedsURL`).

## מבנה הגיליון

- **שורה 1 היא כותרות**, וכל כותרת מסתיימת במפתח באנגלית בסוגריים, למשל `שם המתכון (name)`. אפשר לשנות את הטקסט בעברית ואת סדר העמודות.
- **מתכונים:** `active, name, summary, emoji, mealType, minutes, difficulty, servings, isExpress, isGlutenFree, isAllergenFree, isLowCarb, pantryKeys, ingredients, steps, serveWith, boost, safety, note, tip, tipKind`
- **פעילויות:** `active, name, summary, emoji, category, minutes, ageRanges, steps, note, safety, links`
- **שורות שמדלגים עליהן:** שורה בלי שם, או שתיבת `active` שלה לא מסומנת (TRUE), לא תפורסם.
- **רשימות:** ב-`ingredients` וב-`steps` כותבים פריט בכל שורה בתא (Ctrl+Enter), או מפרידים ב-` | `.
- **מופרדים בפסיקים:** `pantryKeys` (שמות באנגלית מ-`Ingredient`, למשל `banana, egg`) ו-`ageRanges` (`עד גיל 3`, `3-6`, `6-10`, `11+`).
- **קישורים:** `links` הוא קישור בכל שורה בפורמט `תווית | https://...`.
- **ערכים מותרים:**
  - `difficulty`: קל / בינוני
  - `mealType`: ארוחות מבושלות / בלי בישול / מתוקים
  - `category`: מה עושים ביחד / רגע של שקט / בחוץ בקטנה
  - `tipKind`: science / winning / ריק
- **דקות:** `minutes` חייב להיות מספר שלם.

## מה קורה כשמשהו לא תקין

- **שורה לא תקינה:** מדלגים עליה. האזהרה, עם מספר השורה והסיבה, מופיעה בדף ההרצה ב-Actions.
- **מעט מדי תוכן:** אם יוצאים 0 מתכונים או 0 פעילויות, או פחות מחצי מהקובץ הקודם, הקובץ הקודם נשמר וההרצה מסומנת באדום.
- **מקור פיד שנכשל:** אם דיגיטף או קרמל נכשלים, הפריטים מהקובץ הקודם נשמרים ומופיעה אזהרה.
- **קומיטים:** הקבצים נשמרים בריפו רק כשהם השתנו.

## הרצה מקומית

```sh
export RECIPES_CSV_URL="..." ACTIVITIES_CSV_URL="..."
python3 build_content.py
python3 build_feeds.py
```
