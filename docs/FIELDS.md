# أسماء الحقول في ملفات Apify

> ⚠️ هذه الأسماء **متوقعة** من توثيق الأدوات، ولم تُؤكَّد بعد على عينات حقيقية.
> الكود (`tracker/sources/normalize.py`) يجرّب كل الأسماء البديلة بالترتيب، ويقبل أي حقل ناقص.
> عند وصول العينات إلى `tests/fixtures/` يُحدَّث هذا الملف وتُضاف اختبارات عليها.

## كيف يُعرف نوع كل عنصر
| النوع | يُعرف بوجود أحد الحقول |
|---|---|
| تغريدة X | `retweetCount`, `likeCount`, `twitterUrl`, `conversationId`, `fullText` |
| بوست فيسبوك | `pageName`, `postId`, `topReactionsCount`, `facebookId` |
| تعليق فيسبوك | `threadingDepth`, `commentUrl`, `commentId`, أو `profileName` مع `facebookUrl` |
| يُتجاهل | `noResults`، أو عنصر خطأ |

## X (`apidojo/tweet-scraper` و `apidojo/twitter-scraper-lite`)
| الحقل عندنا | الأسماء المجرَّبة بالترتيب |
|---|---|
| post_id | `id`, `id_str`, `tweetId`, `rest_id` |
| text | `fullText`, `full_text`, `text` |
| author_handle | `author.userName`, `author.screen_name`, `user.screen_name` |
| author_name | `author.name`, `user.name` |
| created_at | `createdAt` (صيغة `Tue Nov 18 10:00:00 +0000 2026`), `created_at` |
| likes / reposts / replies / views | `likeCount` / `retweetCount` / `replyCount` / `viewCount` |
| الرد | `isReply`, `inReplyToId`, `conversationId` |

**قاعدة الردود:** التغريدة تُعدّ تعليقاً فقط إن كانت تغريدتها الأصلية (`conversationId`) ضمن البيانات نفسها. تُعدّ مباشرة إذا كان `inReplyToId` يساوي معرّف الأصل. أي رد آخر يُعامل كبوست مستقل، مثل رد يحمل الهاشتاج نفسه.

## فيسبوك (`apify/facebook-posts-scraper`)
| الحقل عندنا | الأسماء المجرَّبة |
|---|---|
| post_id | `postId`, `post_id`, `id`, `facebookId` (وإلا بصمة من الرابط) |
| text | `text`, `message`, `postText` |
| author_name | `pageName`, `user.name` |
| created_at | `time`, `timestamp`, `date` |
| likes / shares / comments | `likes`, `reactionsCount`, `topReactionsCount` / `shares` / `comments`, `commentsCount` |

## تعليقات فيسبوك (`apify/facebook-comments-scraper`)
| الحقل عندنا | الأسماء المجرَّبة |
|---|---|
| comment_id | `id`, `commentId`, `cid`, `commentUrl` |
| الربط بالبوست | `postId`، وإلا مقارنة الرابط `facebookUrl` / `postUrl` / `inputUrl` برابط البوست |
| مباشر؟ | `threadingDepth == 0`، أو عدم وجود `replyToCommentId` / `parentCommentId` |
| author_hash | تجزئة SHA-256 مع salt لـ `profileId` أو `profileUrl` أو `profileName` |

**الخصوصية:** حقول هوية المعلّق (`profileName`, `profileId`, `author`, ...) تُحذف حتى من `raw_json` قبل الحفظ.

## الملفات المقبولة
- JSON (قائمة، أو `{"items": [...]}`)، و JSON Lines، و CSV من Apify (الحقول المتداخلة بصيغة `author/userName`).
- يمكن رفع أكثر من ملف في مهمة واحدة، مثل ملف البوستات مع ملف التعليقات.

## ملف تجريبي
`sample_data/sample_x_hashtag.json` بيانات **مصطنعة بالكامل** بشكل مخرجات X المتوقع. فيه 24 بوستاً و47 رداً على بوستين، بحسابات وهمية. للتجربة فقط.
