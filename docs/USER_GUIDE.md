# User Guide / دليل المستخدم — Khidmeti خدمتي

## العربية

### الزائر
- تصفح مقدمي الخدمات من الصفحة الرئيسية أو صفحة البحث (`/search/`) حسب المدينة والمهنة والحي والتقييم والاسم.
- صفحات المزودين عامة للقراءة، لكن بيانات التواصل الخاصة لا تظهر إلا بعد قبول عرض داخل مهمة.

### إنشاء حساب وتسجيل الدخول
- سجّل برقم موريتاني (`+222` + 8 أرقام) وكلمة مرور قوية (8 أحرف على الأقل) مع الموافقة الإلزامية على سياسة الخصوصية.
- تسجيل الدخول محدود بعد محاولات فاشلة لحماية الحساب.

### العميل
- أنشئ طلب خدمة (عنوان، وصف، مدينة/مقاطعة/حي، مهنة، ميزانية اختيارية، حتى 5 صور).
- الطلب العادي يظهر للمزوّدين المناسبين؛ الطلب المباشر يذهب لمزوّد محدد فقط.
- لا يرى العروض الكاملة إلا صاحب الطلب (والمزوّد يرى عرضه فقط).
- بعد قبول عرض تُنشأ مهمة. معلومات الهاتف/واتساب بين الطرفين تظهر فقط أثناء المهمة النشطة.
- قبل بدء التنفيذ يمكن لأي طرف إلغاء المهمة مع ذكر سبب. بعد بدء التنفيذ يتم فتح نزاع فقط.
- بعد إنجاز العمل: يؤكد العميل، يدفع مباشرة للمزوّد (Bankily/Masrivi/Sedad/نقداً) ثم يرفع إثبات الدفع، والمزوّد يؤكد الاستلام.
- يمكن تقييم المزوّد بعد اكتمال المهمة.

### المزوّد
- أكمل ملفك (الاسم، المهنة، المدينة، الأحياء، واتساب، صورة، معرض، طرق الدفع المحلية).
- أرسل طلب توثيق (هوية + شهادة اختيارية). الوثائق خاصة ولا يراها إلا المزوّد والإدارة.
- قدّم عروضاً على الطلبات المفتوحة؛ لا يمكن تقديم عرض لنفس الطلب مرتين.
- عند قبول عرضك تفتح مهمة ويمكنك التواصل مع العميل داخل المنصة.

### الإدارة (Staff)
- لوحة `/dashboard/`: مستخدمون، بلاغات، نزاعات، توثيق.
- إجراءات الإشراف: تحذير، تعليق/إلغاء تعليق، حذف/إخفاء الهوية وفق القيود.
- النزاعات: مراجعة الأدلة وتسجيل قرار (استمرار/إلغاء/استرداد/رفض).
- طلبات حذف الحساب: مراجعة وتنفيذ أو رفض من صفحة المستخدم أو من Django Admin.

### الخصوصية والبيانات
- سياسة الخصوصية: `/privacy/`.
- مركز الخصوصية: `/accounts/me/privacy/` (تعديل البيانات، تنزيل JSON، طلب حذف الحساب).
- تصدير البيانات يعطي ملف JSON بالبيانات الشخصية المرتبطة بالحساب.

## Français

### Visiteur
- Parcourir les prestataires depuis l’accueil ou la recherche (`/search/`) par ville, métier, quartier, note et nom.
- Les profils publics sont visibles, mais les coordonnées privées ne s’affichent qu’après acceptation d’une offre dans une mission.

### Compte
- Inscription avec numéro mauritanien (`+222` + 8 chiffres), mot de passe fort (8+ caractères) et consentement explicite à la politique de confidentialité.
- La connexion est limitée après des tentatives échouées.

### Client
- Créer une demande (titre, description, ville/moughataa/quartier, métier, budget optionnel, jusqu’à 5 images).
- Une demande normale est visible aux prestataires pertinents ; une demande directe ne vise qu’un prestataire.
- Seul le propriétaire de la demande voit toutes les offres (le prestataire ne voit que la sienne).
- Après acceptation d’une offre, une mission est créée. Téléphone/WhatsApp ne sont visibles qu’aux participants pendant une mission active.
- Avant le début : annulation possible par les deux parties avec motif. Après le début : ouverture d’un litige uniquement.
- Après réalisation : le client confirme, paie directement le prestataire (Bankily/Masrivi/Sedad/espèces), téléverse la preuve ; le prestataire confirme la réception.

### Prestataire
- Compléter le profil (nom, métier, ville, quartiers, WhatsApp, photo, galerie, moyens de paiement locaux).
- Soumettre la vérification (pièce d’identité + diplôme optionnel). Les documents restent privés (prestataire/admin uniquement).
- Envoyer des offres sur les demandes ouvertes ; pas de doublon pour la même demande.

### Administration
- Tableau de bord `/dashboard/` : utilisateurs, signalements, litiges, vérifications.
- Modération : avertir, suspendre/réactiver, supprimer/anonymiser selon contraintes.
- Litiges : examen des preuves et décision.
- Suppressions de compte : traitement/rejet depuis la fiche utilisateur ou l’admin Django.

### Confidentialité
- Politique : `/privacy/`.
- Espace confidentialité : `/accounts/me/privacy/` (modifier infos, exporter JSON, demander suppression).
