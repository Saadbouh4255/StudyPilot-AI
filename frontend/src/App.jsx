import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import {
  ArrowLeft, ArrowRight, Award, BookOpen, Brain, Check, ChevronDown, Clock3,
  Download, FileQuestion, FileText, Flame, GraduationCap, LayoutDashboard,
  LogOut, Menu, MessageCircle, Moon, Plus, Search, Send, Sparkles, Sun, Target, Trophy,
  UploadCloud, X, Settings2, RefreshCw, Paperclip,
} from 'lucide-react'
import { api, downloadReport } from './api'
const MathSpan = lazy(() => import('./MathSpan.jsx'))
import DnaGraph from './DnaGraph.jsx'
import { savePack as saveOfflinePackDb, getPack as getOfflinePackDb, removePack as removeOfflinePackDb, queueAttempt, listPendingAttempts, markAttemptSynced, clearAccountAttempts, hasEncryptedPack, setupPackEncryption, unlockPack, lockPack, lockAllPacks, clearAccountOfflineData, countPendingAttempts } from './offline'

const words = {
  en: { dashboard: 'Dashboard', courses: 'My courses', search: 'Search', progress: 'Progress',
    plan: 'Study Plan & Exam Rescue', exports: 'Export Center & Offline Pack', preferences: 'Preferences', welcome: 'Welcome back', signout: 'Sign out',
    dna: 'Knowledge DNA', mistakes: 'Mistake Detective', teachback: 'Teach Back AI', examrescue: 'Exam Rescue Mode', offlinepack: 'Offline Study Pack', tools: 'Tools', addCourse: 'Add a course', tutor: 'AI Tutor', aiTutor: 'AI Tutor', workspaceLabel: 'Workspace', learningToolsLabel: 'Learning tools', yourWorkspace: 'Your workspace', searchAnything: 'Search anything...', skipToMain: 'Skip to main content', loadingSpace: 'Loading your space...', mainNav: 'Main navigation', closeMenu: 'Close menu', openMenu: 'Open menu', progressNextLevel: 'Progress to next level', searchAllMaterials: 'Search all learning materials', languageLabel: 'Language', mobileNavLabel: 'Mobile navigation', loadingLabel: 'Loading', madeForLearn: 'Made for the way you learn.', themeToggle: 'Toggle theme', themeLight: 'Light theme', themeDark: 'Dark theme', themeSystem: 'Default (dark) theme' },
  fr: { dashboard: 'Tableau de bord', courses: 'Mes cours', search: 'Recherche', progress: 'Progrès',
    plan: 'Plan d’étude et révision d’urgence', exports: 'Centre d’export et pack hors ligne', preferences: 'Préférences', welcome: 'Bon retour', signout: 'Déconnexion',
    dna: 'ADN des connaissances', mistakes: "Détective d'erreurs", teachback: 'Teach Back AI', examrescue: 'Mode Exam Rescue', offlinepack: 'Pack hors ligne', tools: 'Outils', addCourse: 'Ajouter un cours', tutor: 'Tuteur IA', aiTutor: 'Tuteur IA', workspaceLabel: 'Espace de travail', learningToolsLabel: 'Outils d’apprentissage', yourWorkspace: 'Votre espace', searchAnything: 'Rechercher...', skipToMain: 'Aller au contenu principal', loadingSpace: 'Chargement de votre espace...', mainNav: 'Navigation principale', closeMenu: 'Fermer le menu', openMenu: 'Ouvrir le menu', progressNextLevel: 'Progression vers le niveau suivant', searchAllMaterials: 'Rechercher dans tous vos supports', languageLabel: 'Langue', mobileNavLabel: 'Navigation mobile', loadingLabel: 'Chargement', madeForLearn: 'Conçu pour votre façon d’apprendre.', themeToggle: 'Changer de thème', themeLight: 'Thème clair', themeDark: 'Thème sombre', themeSystem: 'Thème par défaut (sombre)' },
  ar: { dashboard: 'لوحة التحكم', courses: 'دوراتي', search: 'بحث', progress: 'تقدمي',
    plan: 'خطة الدراسة والإنقاذ قبل الامتحان', exports: 'مركز التصدير وحزمة دون اتصال', preferences: 'التفضيلات', welcome: 'مرحبًا بعودتك', signout: 'تسجيل الخروج',
    dna: 'خريطة المعرفة', mistakes: 'محقق الأخطاء', teachback: 'علّم الذكاء الاصطناعي', examrescue: 'إنقاذ الامتحان', offlinepack: 'حزمة دون اتصال', tools: 'الأدوات', addCourse: 'إضافة مقرر', tutor: 'المعلم الذكي', aiTutor: 'المعلم الذكي', workspaceLabel: 'مساحة العمل', learningToolsLabel: 'أدوات التعلم', yourWorkspace: 'مساحة عملك', searchAnything: 'ابحث عن أي شيء...', skipToMain: 'تخطَّ إلى المحتوى الرئيسي', loadingSpace: 'جارٍ تحميل مساحتك...', mainNav: 'التنقل الرئيسي', closeMenu: 'إغلاق القائمة', openMenu: 'فتح القائمة', progressNextLevel: 'التقدم نحو المستوى التالي', searchAllMaterials: 'البحث في جميع المواد', languageLabel: 'اللغة', mobileNavLabel: 'التنقل عبر الجوال', loadingLabel: 'جارٍ التحميل', madeForLearn: 'صُنع ليتناسب مع طريقة تعلمك.', themeToggle: 'تبديل المظهر', themeLight: 'المظهر الفاتح', themeDark: 'المظهر الداكن', themeSystem: 'المظهر الافتراضي (الداكن)' },
}
// Student-facing copy for loading / waiting / error states, fully localized.
// Technical details (provider names, quotas, retries, endpoints) stay in
// backend logs only; studentText() maps any raw server message to friendly copy.
const STR = {
  en: {
    busyAssistant: 'Our study assistant is helping a lot of students right now. Please give it a moment and try again — your work is safe.',
    genericError: "Something didn't go as planned. Please try again in a moment.",
    connectionError: "We couldn't reach the server. Please check your connection and try again.",
    unavailable: 'This study tool is temporarily unavailable. Please try again later.',
    previewBanner: "Preview mode — AI study tools aren't available right now, but you can explore the interface.",
    chooseCount: 'Please choose between 1 and 50 questions.',
    chooseConcept: 'Please select at least one concept from your course.',
    askFirst: 'Please write your question first.', chooseCourse: 'Please open a course first, then try again.',
    analysisReading: 'Reading your course…',
    analysisFinding: 'Finding the key ideas…',
    analysisPreparing: 'Preparing your revision materials…',
    analysisReady: 'Your course is ready soon…',
    analysisWaiting: 'This page updates automatically — you can leave and come back anytime.',
    analysisFailedTitle: "We couldn't prepare this course yet",
    analysisFailedBody: "Your course is saved. Please try again — we'll pick up where we left off.",
    retryPrepare: 'Continue preparing',
    preparingCourse: 'Preparing your course',
    needsAttention: 'Needs a little attention',
    quizPreparing: 'Preparing your questions in the background…',
    quizWaiting: 'This can take a little while for large quizzes. You can keep studying in other sections meanwhile.',
    quizQuotaWait: 'The study service is busy right now — generation resumes automatically in about {seconds} seconds. Your saved questions are kept.',
    quizStartWith: 'Start with {count} questions', quizKeepWaiting: 'Continue waiting',
    quizNoQuestionsYet: 'No questions are ready yet. You can keep waiting \u2014 generation continues in the background, or cancel and try again later.',
    quizFailed: "We couldn't finish preparing those questions. Your saved progress is kept — you can resume below.",
    quizCount: 'Number of questions', difficulty: 'Difficulty', coverage: 'Coverage',
    entireCourse: 'Entire course', specificConcepts: 'Specific concepts', weakPoints: 'My weak points',
    easy: 'Easy', medium: 'Medium', hard: 'Hard', mixed: 'Mixed',
    generateQuiz: 'Generate a new quiz', cancelGeneration: 'Cancel generation', resumeGeneration: 'Resume generation',
    resumeSaved: 'Generation stopped. Your saved questions are kept.',
    dnaLoading: 'Mapping your concepts…',
    tutorThinking: 'Your tutor is thinking…',
    sendQuestion: 'Send question', dismiss: 'Dismiss message', sourceReference: 'Course source', page: 'Page', webSources: 'Web sources',
    basisCourse: 'Course-based', basisGeneral: 'General knowledge', basisWeb: 'Web research', basisMixed: 'Course + web',
    webUnavailable: 'Web search was unavailable; this answer uses course material or general knowledge.',
    responseInterrupted: 'Response interrupted. Your message is preserved above.', tutorFailed: 'Your tutor could not answer right now. Your message is preserved above.',
    offlineLocked: 'Your offline pack is locked. Unlock it before saving attempts offline.', unlockOffline: 'Unlock your offline pack to sync pending attempts.',
    contextTooLarge: 'This request is too large for the selected AI model. Please try again with a shorter course or question.',
    quizTakingLonger: 'Quiz generation is taking longer than expected — check back shortly.',
    tutorPlaceholder: 'Ask a question about this course...', tutorAskLabel: 'Ask your tutor',
    savedOnDevice: 'saved on this device', smartMode: 'Smart', customMode: 'Custom', smartQuizLabel: 'Smart quiz',
    smartDescription: 'Questions are chosen automatically to cover the most examinable ideas in this course.',
    refreshAnalysis: 'Refresh analysis', reanalyzing: 'Preparing an updated version of this course…',
    thisFile: 'This file', unitSlide: 'Slide', unitSheet: 'Sheet', unitSection: 'Section', rowLabel: 'Row',
    errUnsupported: "{file} isn't in a supported format. Please use one of these: {formats}. Convert the file or choose a different one, then try again.",
    errFileTooLarge: '{file} is too large. The maximum file size is {mb} MB. Choose a smaller file or split the document, then try again.',
    errDocTooLarge: '{file} contains too much content (more than {chars} characters or {units} pages/slides/sheets). Split it into smaller parts, then try again.',
    errCorrupted: '{file} appears to be damaged or incomplete, so its text could not be read. Re-export or re-download the file, then try again.',
    errProtected: '{file} is password-protected. Remove the password, or export an unlocked copy, then try again.',
    errEmpty: '{file} contains no readable text. Choose a document that contains text, or a clearer scan.',
    errUnreadable: "{file} could not be read — it may be a low-quality scan. Try a clearer scan or a text-based document.",
    errOcrUnavailable: "{file} is an image or a scan, and reading it isn't available right now. Please try a text-based document instead.",
    errMissingFile: 'Please choose a file first.',
    errGoogleNotConfigured: 'Google import is not available right now. Export your document (File → Download as Word, PDF, Excel or PowerPoint), then upload the file here.',
    errGoogleFailed: "We couldn't import that Google file. Check the link and the sharing settings, or export it (File → Download) and upload the file instead.",
    errTooManyAttachments: 'You already have {max} attached documents. Remove one, then attach another.',
    errDailyLimit: "You've reached today's study service limit. Your work is saved — please come back later.",
    errDailyLimitAt: "You've reached today's study service limit. Your work is saved — it will be available again at {time}.",
    errRetryAt: 'You can try again at {time}.',
    errCourseNotReady: 'This course is still being prepared. Please wait for it to finish, then try again.',
    errInvalidCredentials: 'Incorrect username or password. Please check them and try again, or create an account.',
    usernameTaken: 'This username is already taken. Please choose another one.',
    usernameRules: 'Please use a username of 3–50 letters, numbers or underscores.',
    passwordRules: 'Please choose a stronger password — at least 8 characters, and not a common or purely numeric one.',
    passwordSimilar: 'Your password is too similar to your username. Please choose a different password.',
    passwordCommon: 'This password is too common. Please choose a less common password.',
    passwordShort: 'Your password is too short. Please use at least 8 characters.',
    passwordNumeric: 'Your password cannot be purely numeric. Please add letters or symbols.',
  },
  fr: {
    busyAssistant: "Notre assistant d'étude est très sollicité en ce moment. Veuillez patienter un instant puis réessayer — votre travail est en sécurité.",
    genericError: "Quelque chose n'a pas fonctionné comme prévu. Veuillez réessayer dans un instant.",
    connectionError: 'Impossible de joindre le serveur. Vérifiez votre connexion puis réessayez.',
    unavailable: "Cet outil d'étude est temporairement indisponible. Veuillez réessayer plus tard.",
    previewBanner: "Mode aperçu — les outils d'étude IA ne sont pas disponibles pour le moment, mais vous pouvez explorer l'interface.",
    chooseCount: 'Veuillez choisir entre 1 et 50 questions.',
    chooseConcept: 'Veuillez sélectionner au moins un concept de votre cours.',
    askFirst: 'Veuillez d’abord écrire votre question.', chooseCourse: 'Veuillez d’abord ouvrir un cours, puis réessayer.',
    analysisReading: 'Lecture de votre cours…',
    analysisFinding: 'Recherche des idées clés…',
    analysisPreparing: 'Préparation de vos supports de révision…',
    analysisReady: 'Votre cours sera bientôt prêt…',
    analysisWaiting: 'Cette page se met à jour automatiquement — vous pouvez la quitter et revenir à tout moment.',
    analysisFailedTitle: "Nous n'avons pas encore pu préparer ce cours",
    analysisFailedBody: 'Votre cours est enregistré. Veuillez réessayer — nous continuerons là où nous étions.',
    retryPrepare: 'Continuer la préparation',
    preparingCourse: 'Préparation de votre cours',
    needsAttention: 'Demande un peu d\u2019attention',
    quizPreparing: 'Préparation de vos questions en arrière-plan…',
    quizWaiting: 'Cela peut prendre un moment pour les grands quiz. Vous pouvez continuer à étudier dans d\u2019autres sections.',
    quizQuotaWait: 'Le service d’étude est occupé — la génération reprend automatiquement dans environ {seconds} secondes. Vos questions enregistrées sont conservées.',
    quizStartWith: 'Commencer avec {count} questions', quizKeepWaiting: 'Continuer à attendre',
    quizNoQuestionsYet: 'Aucune question n’est pas encore prête. Vous pouvez continuer à attendre \u2014 la génération se poursuit en arrière-plan, ou annulez et réessayez plus tard.',
    quizFailed: "Nous n'avons pas pu terminer la préparation de ces questions. Votre progression est conservée — vous pouvez reprendre ci-dessous.",
    quizCount: 'Nombre de questions', difficulty: 'Difficulté', coverage: 'Couverture',
    entireCourse: 'Cours entier', specificConcepts: 'Concepts spécifiques', weakPoints: 'Mes points faibles',
    easy: 'Facile', medium: 'Moyen', hard: 'Difficile', mixed: 'Mixte',
    generateQuiz: 'Générer un nouveau quiz', cancelGeneration: 'Annuler la génération', resumeGeneration: 'Reprendre la génération',
    resumeSaved: 'La génération s\u2019est arrêtée. Vos questions enregistrées sont conservées.',
    dnaLoading: 'Cartographie de vos concepts…',
    tutorThinking: 'Votre tuteur réfléchit…',
    sendQuestion: 'Envoyer la question', dismiss: 'Fermer le message', sourceReference: 'Source du cours', page: 'Page', webSources: 'Sources web',
    basisCourse: 'Basé sur le cours', basisGeneral: 'Connaissances générales', basisWeb: 'Recherche web', basisMixed: 'Cours + web',
    webUnavailable: 'La recherche web est indisponible ; cette réponse utilise le cours ou des connaissances générales.',
    responseInterrupted: 'Réponse interrompue. Votre message est conservé ci-dessus.', tutorFailed: 'Votre tuteur ne peut pas répondre pour le moment. Votre message est conservé ci-dessus.',
    offlineLocked: 'Votre pack hors ligne est verrouillé. Déverrouillez-le avant d’enregistrer des tentatives hors ligne.', unlockOffline: 'Déverrouillez votre pack hors ligne pour synchroniser les tentatives en attente.',
    contextTooLarge: 'Cette demande est trop volumineuse pour le modèle IA sélectionné. Veuillez réessayer avec un cours ou une question plus courts.',
    quizTakingLonger: 'La génération du quiz prend plus de temps que prévu — revenez dans un instant.',
    tutorPlaceholder: 'Posez une question sur ce cours...', tutorAskLabel: 'Demandez à votre tuteur',
    savedOnDevice: 'enregistré sur cet appareil', smartMode: 'Intelligent', customMode: 'Personnalisé', smartQuizLabel: 'Quiz intelligent',
    smartDescription: 'Les questions sont choisies automatiquement pour couvrir les idées les plus examinables de ce cours.',
    refreshAnalysis: 'Actualiser l’analyse', reanalyzing: 'Préparation d’une version mise à jour de ce cours…',
    thisFile: 'Ce fichier', unitSlide: 'Diapositive', unitSheet: 'Feuille', unitSection: 'Section', rowLabel: 'Ligne',
    errUnsupported: "{file} n’est pas dans un format pris en charge. Veuillez utiliser l’un de ceux-ci : {formats}. Convertissez le fichier ou choisissez-en un autre, puis réessayez.",
    errFileTooLarge: '{file} est trop volumineux. La taille maximale est de {mb} Mo. Choisissez un fichier plus petit ou divisez le document, puis réessayez.',
    errDocTooLarge: '{file} contient trop de contenu (plus de {chars} caractères ou {units} pages/diapositives/feuilles). Divisez-le en parties plus petites, puis réessayez.',
    errCorrupted: '{file} semble endommagé ou incomplet, son texte n’a pas pu être lu. Réexportez ou retéléchargez le fichier, puis réessayez.',
    errProtected: '{file} est protégé par un mot de passe. Retirez le mot de passe, ou exportez une copie déverrouillée, puis réessayez.',
    errEmpty: '{file} ne contient aucun texte lisible. Choisissez un document contenant du texte, ou un scan plus net.',
    errUnreadable: '{file} n’a pas pu être lu — il s’agit peut-être d’un scan de mauvaise qualité. Essayez un scan plus net ou un document texte.',
    errOcrUnavailable: '{file} est une image ou un scan, et sa lecture n’est pas disponible pour le moment. Essayez plutôt un document texte.',
    errMissingFile: 'Veuillez d’abord choisir un fichier.',
    errGoogleNotConfigured: 'L’importation Google n’est pas disponible pour le moment. Exportez votre document (Fichier → Télécharger au format Word, PDF, Excel ou PowerPoint), puis importez le fichier ici.',
    errGoogleFailed: 'Nous n’avons pas pu importer ce fichier Google. Vérifiez le lien et les paramètres de partage, ou exportez-le (Fichier → Télécharger) et importez le fichier.',
    errTooManyAttachments: 'Vous avez déjà {max} documents joints. Retirez-en un, puis joignez-en un autre.',
    errDailyLimit: 'Vous avez atteint la limite quotidienne du service d’étude. Votre travail est enregistré — revenez plus tard.',
    errDailyLimitAt: 'Vous avez atteint la limite quotidienne du service d’étude. Votre travail est enregistré — il sera à nouveau disponible à {time}.',
    errRetryAt: 'Vous pourrez réessayer à {time}.',
    errCourseNotReady: 'Ce cours est encore en préparation. Veuillez attendre la fin, puis réessayer.',
    errInvalidCredentials: 'Nom d’utilisateur ou mot de passe incorrect. Vérifiez-les et réessayez, ou créez un compte.',
    usernameTaken: 'Ce nom d’utilisateur est déjà pris. Veuillez en choisir un autre.',
    usernameRules: 'Veuillez utiliser un nom d’utilisateur de 3 à 50 lettres, chiffres ou tirets bas.',
    passwordRules: 'Veuillez choisir un mot de passe plus sûr — au moins 8 caractères, ni courant ni purement numérique.',
    passwordSimilar: 'Votre mot de passe est trop similaire à votre nom d’utilisateur. Veuillez en choisir un autre.',
    passwordCommon: 'Ce mot de passe est trop courant. Veuillez en choisir un moins courant.',
    passwordShort: 'Votre mot de passe est trop court. Veuillez utiliser au moins 8 caractères.',
    passwordNumeric: 'Votre mot de passe ne peut pas être purement numérique. Ajoutez des lettres ou des symboles.',
  },
  ar: {
    busyAssistant: 'مساعد الدراسة منشغل مع طلاب كثيرين الآن. يرجى الانتظار قليلاً ثم المحاولة مجدداً — عملك محفوظ بأمان.',
    genericError: 'حدث خطأ غير متوقع. يرجى المحاولة مجدداً بعد قليل.',
    connectionError: 'تعذر الاتصال بالخادم. يرجى التحقق من اتصالك ثم المحاولة مجدداً.',
    unavailable: 'أداة الدراسة هذه غير متاحة مؤقتاً. يرجى المحاولة لاحقاً.',
    previewBanner: 'وضع المعاينة — أدوات الدراسة بالذكاء الاصطناعي غير متاحة حالياً، لكن يمكنك استكشاف الواجهة.',
    chooseCount: 'يرجى اختيار ما بين سؤال واحد و٥٠ سؤالاً.',
    chooseConcept: 'يرجى اختيار مفهوم واحد على الأقل من مقررك.',
    askFirst: 'يرجى كتابة سؤالك أولاً.', chooseCourse: 'يرجى فتح مقرر أولاً ثم المحاولة مجدداً.',
    analysisReading: 'جارٍ قراءة المقرر…',
    analysisFinding: 'جارٍ إيجاد الأفكار الرئيسية…',
    analysisPreparing: 'جارٍ تجهيز مواد المراجعة…',
    analysisReady: 'مقررك سيكون جاهزاً قريباً…',
    analysisWaiting: 'تتحدث هذه الصفحة تلقائياً — يمكنك المغادرة والعودة في أي وقت.',
    analysisFailedTitle: 'لم نتمكن بعد من تجهيز هذا المقرر',
    analysisFailedBody: 'مقررك محفوظ. يرجى المحاولة مجدداً — سنكمل من حيث توقفنا.',
    retryPrepare: 'متابعة التجهيز',
    preparingCourse: 'جارٍ تجهيز مقررك',
    needsAttention: 'يحتاج إلى انتباه بسيط',
    quizPreparing: 'جارٍ تجهيز أسئلتك في الخلفية…',
    quizWaiting: 'قد يستغرق ذلك وقتاً قصيراً للاختبارات الكبيرة. يمكنك مواصلة الدراسة في أقسام أخرى.',
    quizQuotaWait: 'خدمة الدراسة مشغولة الآن — يستأنف الإنشاء تلقائياً بعد حوالي {seconds} ثانية. أسئلتك المحفوظة محفوظة.',
    quizStartWith: 'ابدأ بـ {count} أسئلة', quizKeepWaiting: 'مواصلة الانتظار',
    quizNoQuestionsYet: 'لا أسئلة جاهزة بعد. يمكنك مواصلة الانتظار \u2014 يستمر الإنشاء في الخلفية، أو ألغِ وحاول لاحقاً.',
    quizFailed: 'تعذر إكمال تجهيز الأسئلة. تقدمك محفوظ — يمكنك المتابعة أدناه.',
    quizCount: 'عدد الأسئلة', difficulty: 'الصعوبة', coverage: 'التغطية',
    entireCourse: 'المقرر كاملاً', specificConcepts: 'مفاهيم محددة', weakPoints: 'نقاط ضعفي',
    easy: 'سهل', medium: 'متوسط', hard: 'صعب', mixed: 'مختلط',
    generateQuiz: 'إنشاء اختبار جديد', cancelGeneration: 'إلغاء الإنشاء', resumeGeneration: 'استئناف الإنشاء',
    resumeSaved: 'توقف الإنشاء. أسئلتك المحفوظة محفوظة.',
    dnaLoading: 'جارٍ رسم خريطة المفاهيم…',
    tutorThinking: 'المدرّس يفكر…',
    sendQuestion: 'أرسل السؤال', dismiss: 'إغلاق الرسالة', sourceReference: 'مصدر المقرر', page: 'صفحة', webSources: 'مصادر الويب',
    basisCourse: 'من المقرر', basisGeneral: 'معرفة عامة', basisWeb: 'بحث على الويب', basisMixed: 'المقرر + الويب',
    webUnavailable: 'تعذر البحث على الويب؛ تعتمد هذه الإجابة على المقرر أو المعرفة العامة.',
    responseInterrupted: 'انقطعت الإجابة. رسالتك محفوظة أعلاه.', tutorFailed: 'تعذر على المدرّس الإجابة الآن. رسالتك محفوظة أعلاه.',
    offlineLocked: 'حزمة عدم الاتصال مقفلة. افتحها قبل حفظ المحاولات دون اتصال.', unlockOffline: 'افتح حزمة عدم الاتصال لمزامنة المحاولات المعلقة.',
    contextTooLarge: 'هذا الطلب كبير جداً بالنسبة لنموذج الذكاء الاصطناعي المحدد. يرجى المحاولة بمقرر أو سؤال أقصر.',
    quizTakingLonger: 'يستغرق إنشاء الاختبار وقتاً أطول من المتوقع — عد بعد قليل.',
    tutorPlaceholder: 'اسأل سؤالاً حول هذا المقرر...', tutorAskLabel: 'اسأل مدرّسك',
    savedOnDevice: 'محفوظ على هذا الجهاز', smartMode: 'ذكي', customMode: 'مخصص', smartQuizLabel: 'اختبار ذكي',
    smartDescription: 'تُختار الأسئلة تلقائياً لتغطية الأفكار الأكثر قابلية للامتحان في هذا المقرر.',
    refreshAnalysis: 'تحديث التحليل', reanalyzing: 'جارٍ تجهيز نسخة محدّثة من هذا المقرر…',
    thisFile: 'هذا الملف', unitSlide: 'شريحة', unitSheet: 'ورقة', unitSection: 'قسم', rowLabel: 'صف',
    errUnsupported: '{file} ليس بصيغة مدعومة. يرجى استخدام إحدى هذه الصيغ: {formats}. حوّل الملف أو اختر ملفاً آخر ثم حاول مجدداً.',
    errFileTooLarge: '{file} كبير جداً. الحد الأقصى لحجم الملف هو {mb} MB. اختر ملفاً أصغر أو قسّم المستند ثم حاول مجدداً.',
    errDocTooLarge: '{file} يحتوي على محتوى أكثر مما يمكن معالجته (أكثر من {chars} حرف أو {units} صفحة/شريحة/ورقة). قسّمه إلى أجزاء أصغر ثم حاول مجدداً.',
    errCorrupted: '{file} يبدو تالفاً أو ناقصاً، لذلك تعذر قراءة نصه. أعد تصدير الملف أو تنزيله ثم حاول مجدداً.',
    errProtected: '{file} محمي بكلمة مرور. أزل كلمة المرور، أو صدّر نسخة غير مقفلة، ثم حاول مجدداً.',
    errEmpty: '{file} لا يحتوي على نص مقروء. اختر مستنداً يحتوي على نص، أو مسحاً أوضح.',
    errUnreadable: '{file} تعذرت قراءته — قد يكون مسحاً منخفض الجودة. جرّب مسحاً أوضح أو مستنداً نصياً.',
    errOcrUnavailable: '{file} صورة أو مسح ضوئي، وقراءته غير متاحة حالياً. يرجى تجربة مستند نصي بدلاً من ذلك.',
    errMissingFile: 'يرجى اختيار ملف أولاً.',
    errGoogleNotConfigured: 'استيراد Google غير متاح حالياً. صدّر مستندك (ملف ← تنزيل بصيغة Word أو PDF أو Excel أو PowerPoint)، ثم ارفع الملف هنا.',
    errGoogleFailed: 'تعذر استيراد ملف Google هذا. تحقق من الرابط وإعدادات المشاركة، أو صدّره (ملف ← تنزيل) وارفع الملف بدلاً من ذلك.',
    errTooManyAttachments: 'لديك بالفعل {max} مستندات مرفقة. أزل مستنداً ثم أرفق مستنداً آخر.',
    errDailyLimit: 'لقد بلغت حد الخدمة اليومي للدراسة. عملك محفوظ — يرجى العودة لاحقاً.',
    errDailyLimitAt: 'لقد بلغت حد الخدمة اليومي للدراسة. عملك محفوظ — سيكون متاحاً مجدداً في {time}.',
    errRetryAt: 'يمكنك المحاولة مجدداً في {time}.',
    errCourseNotReady: 'ما زال هذا المقرر قيد التجهيز. يرجى انتظار اكتماله ثم المحاولة مجدداً.',
    errInvalidCredentials: 'اسم المستخدم أو كلمة المرور غير صحيحة. يرجى التحقق منهما والمحاولة مجدداً، أو إنشاء حساب.',
    usernameTaken: 'اسم المستخدم هذا مستخدم بالفعل. يرجى اختيار اسم آخر.',
    usernameRules: 'يرجى استخدام اسم مستخدم من ٣ إلى ٥٠ حرفاً أو رقماً أو شرطة سفلية.',
    passwordRules: 'يرجى اختيار كلمة مرور أقوى — ٨ أحرف على الأقل، وليست شائعة أو رقمية بالكامل.',
    passwordSimilar: 'كلمة المرور مشابهة جداً لاسم المستخدم. يرجى اختيار كلمة مرور أخرى.',
    passwordCommon: 'كلمة المرور شائعة جداً. يرجى اختيار كلمة مرور أقل شيوعاً.',
    passwordShort: 'كلمة المرور قصيرة جداً. يرجى استخدام 8 أحرف على الأقل.',
    passwordNumeric: 'لا يمكن أن تكون كلمة المرور رقمية بالكامل. أضف أحرفاً أو رموزاً.',
  },
}

// Additional localized copy (merged into STR locales above).
const STR_EXTRA = {
  en: { quizGenerationProgress: 'Quiz generation progress', quizProgress: 'Quiz progress',
    quizAnswered: '{done} of {total} answered', suggestedFollowups: 'Suggested follow-up questions',
    keyTakeaway: 'Key takeaway' },
  fr: { quizGenerationProgress: 'Progression de la génération du quiz', quizProgress: 'Progression du quiz',
    quizAnswered: '{done} sur {total} répondues', suggestedFollowups: 'Questions de suivi suggérées',
    keyTakeaway: 'À retenir' },
  ar: { quizGenerationProgress: 'تقدم إنشاء الاختبار', quizProgress: 'تقدم الاختبار',
    quizAnswered: 'تمت الإجابة عن {done} من {total}', suggestedFollowups: 'أسئلة متابعة مقترحة',
    keyTakeaway: 'خلاصة أساسية' },
}
for (const _locale of ['en', 'fr', 'ar']) Object.assign(STR[_locale], STR_EXTRA[_locale])
const uiText = (lang) => STR[lang] || STR.en

// Map any raw (possibly technical) server message to friendly student copy.
function studentText(raw, lang = 'en') {
  if (!raw || typeof raw !== 'string') return raw
  const s = uiText(lang)
  if (/question_count|between 1 and 50/i.test(raw)) return s.chooseCount
  if (/concepts must|selected concepts/i.test(raw)) return s.chooseConcept
  if (/valid course_id|provide a valid course/i.test(raw)) return s.chooseCourse
  if (/details are required|details must be/i.test(raw)) return s.askFirst
  if (/tutor request failed|tutor could not answer/i.test(raw)) return s.tutorFailed
  if (/offline pack is locked|pack is locked|unlock it before saving/i.test(raw)) return s.offlineLocked
  if (/pending offline attempts are encrypted|unlock your offline pack to sync/i.test(raw)) return s.unlockOffline
  if (/still being analyzed|still being prepared/i.test(raw)) return s.errCourseNotReady
  if (/incorrect username or password/i.test(raw)) return s.errInvalidCredentials
  if (/username is already taken|already exists/i.test(raw) && /username/i.test(raw)) return s.usernameTaken
  if (/username of 3|letters, numbers or underscores/i.test(raw)) return s.usernameRules
  if (/password.*too|too short|too common|entirely numeric|password must/i.test(raw)) return s.passwordRules
  if (/quiz generation is taking longer|taking longer than expected/i.test(raw)) return s.quizTakingLonger
  if (/context_too_large|context length|context window|too large for the selected AI model|maximum context/i.test(raw)) return s.contextTooLarge
  if (/cited a passage|could not cite|does not exist in the course/i.test(raw)) return s.unavailable
  if (/rate.?limit|quota|429|too many requests|busy/i.test(raw)) return s.busyAssistant
  if (/timeout|timed out|network|reach the server|could not be reached|failed to fetch|connection/i.test(raw)) return s.connectionError
  if (/groq|api key|credential|authentication failed|unsupported.*model|model.*unavailable|configure.*server|provider|missing_api_key|demo|demonstration/i.test(raw)) return s.unavailable
  if (/\b\d{3}\b|https?:|endpoint|\btokens?\b|chunk|worker|process_ai_jobs|scheduler|\bjson\b|conversation context|history must/i.test(raw)) return s.genericError
  if (/exception|traceback|stack trace|sqlite|django|operationalerror|integrityerror|valueerror|typeerror|keyerror/i.test(raw)) return s.genericError
  if (/\.py\b|\/api\/|\bsql\b|timeouterror|quotaexceeded|notallowederror|securityerror/i.test(raw)) return s.genericError
  // Plain internal copy (already student-facing strings composed in this
  // file) passes through; server-originated failures now arrive with a
  // stable `code` and are localized by localizedError() instead.
  return raw
}

// Primary error contract: backend returns a stable `code` (+ details/kind/
// retry_after); the student sees specific localized copy naming the file
// or action, what went wrong, and how to recover. Times are shown only
// when the provider supplied a reliable retry delay.
function localizedError(error, lang = 'en', fileName = '') {
  const s = uiText(lang)
  const code = error?.code || ''
  const details = error?.details || {}
  const file = fileName || error?.fileName || ''
  const fileLabel = file ? `“${file}”` : s.thisFile
  const fill = (tpl) => tpl
    .replaceAll('{file}', fileLabel)
    .replaceAll('{formats}', details.formats || '')
    .replaceAll('{mb}', String(details.max_file_mb ?? 20))
    .replaceAll('{chars}', Number(details.max_chars ?? 1000000).toLocaleString(lang === 'ar' ? 'ar' : lang))
    .replaceAll('{units}', String(details.max_units ?? 500))
    .replaceAll('{max}', String(details.max_attachments ?? 20))
  const retryTime = () => {
    const secs = Number(error?.retryAfter)
    if (!Number.isFinite(secs) || secs <= 0) return ''
    return new Date(Date.now() + secs * 1000).toLocaleTimeString(
      lang === 'ar' ? 'ar' : lang === 'fr' ? 'fr-FR' : 'en-US',
      { hour: '2-digit', minute: '2-digit' })
  }
  switch (code) {
    case 'unsupported_format': return fill(s.errUnsupported)
    case 'file_too_large': return fill(s.errFileTooLarge)
    case 'document_too_large': return fill(s.errDocTooLarge)
    case 'corrupted_document': return fill(s.errCorrupted)
    case 'protected_document': return fill(s.errProtected)
    case 'empty_document': return fill(s.errEmpty)
    case 'unreadable_document': return fill(s.errUnreadable)
    case 'ocr_unavailable': return fill(s.errOcrUnavailable)
    case 'missing_file': return s.errMissingFile
    case 'google_not_configured': return s.errGoogleNotConfigured
    case 'google_import_failed': return s.errGoogleFailed
    case 'too_many_attachments': return fill(s.errTooManyAttachments)
    case 'course_not_ready': return s.errCourseNotReady
    case 'invalid_credentials': return s.errInvalidCredentials
    case 'context_too_large': return s.contextTooLarge
    case 'quota_exceeded': {
      const at = retryTime()
      return at ? fill(s.errDailyLimitAt.replace('{time}', at)) : s.errDailyLimit
    }
    case 'rate_limited':
    case 'quota_deferred': {
      if (error?.kind === 'daily' || code === 'quota_exceeded') {
        const at = retryTime()
        return at ? s.errDailyLimitAt.replace('{time}', at) : s.errDailyLimit
      }
      const at = retryTime()
      return at ? `${s.busyAssistant} ${s.errRetryAt.replace('{time}', at)}` : s.busyAssistant
    }
    case 'username_invalid': return s.usernameRules
    case 'username_taken': return s.usernameTaken
    case 'password_similar': return s.passwordSimilar
    case 'password_common': return s.passwordCommon
    case 'password_short': return s.passwordShort
    case 'password_numeric': return s.passwordNumeric
    case 'password_invalid': return s.passwordRules
    default:
      return studentText(error?.message || '', lang)
  }
}

function AiDots({ label }) {
  return <span className="ai-dots" role="status" aria-label={label || 'Loading'}><span /><span /><span /></span>
}

function SkeletonLines({ count = 3 }) {
  return <div className="skeleton-wrap" aria-hidden="true">{Array.from({ length: count }, (_, i) => <div className="skeleton-line" key={i} style={{ width: `${92 - i * 14}%` }} />)}</div>
}

const subjects = ['Mathematics', 'Science', 'History', 'Languages', 'Technology', 'Business', 'Arts', 'Other']
const navigation = [
  { id: 'dashboard', icon: LayoutDashboard, label: 'dashboard' },
  { id: 'courses', icon: BookOpen, label: 'courses' },
  { id: 'search', icon: Search, label: 'search' },
  { id: 'progress', icon: Trophy, label: 'progress' },
  { id: 'tutor', icon: MessageCircle, label: 'aiTutor' },
  { id: 'plan', icon: Target, label: 'plan' },
  { id: 'exports', icon: Download, label: 'exports' },
  { id: 'preferences', icon: Settings2, label: 'preferences' },
]

function Brand({ lang }) {
  const brandLang = lang || (typeof navigator !== 'undefined' && navigator.language?.startsWith('fr') ? 'fr' : typeof navigator !== 'undefined' && navigator.language?.startsWith('ar') ? 'ar' : 'en')
  const tagline = brandLang === 'fr' ? 'N’étudiez pas seulement. Comprenez.' : brandLang === 'ar' ? 'لا تدرس فقط. افهم.' : "Don't just study. Understand."
  return <span className="brand"><span className="brand-mark"><GraduationCap size={21} strokeWidth={2.5} /></span>
    <span>StudyPilot<span>.</span><small>{tagline}</small></span></span>
}

function Notice({ notice, clear, lang = 'en' }) {
  const message = notice?.error
    ? localizedError(notice.error, lang, notice.fileName || '')
    : (notice?.text ? studentText(notice.text, lang) : '')
  if (!message) return null
  return <div className="notice" role="alert"><span>{message}</span>
    <button className="icon-button" type="button" onClick={clear} aria-label={uiText(lang).dismiss}><X size={17} /></button>
  </div>
}

function renderInline(text, keyPrefix) {
  const parts = []
  let rest = String(text || '')
  let key = 0
  const re = /(\$[^$]+\$|\\\([^)]+\\\)|`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g
  let last = 0
  let m
  while ((m = re.exec(rest))) {
    if (m.index > last) parts.push(rest.slice(last, m.index))
    const token = m[0]
    if (token.startsWith('$')) parts.push(<MathView key={`${keyPrefix}-${key++}`} tex={token.slice(1,-1)} />)
    else if (token.startsWith('\\(')) parts.push(<MathView key={`${keyPrefix}-${key++}`} tex={token.slice(2,-2)} />)
    else if (token.startsWith('`')) parts.push(<code key={`${keyPrefix}-${key++}`} className="inline-code">{token.slice(1,-1)}</code>)
    else if (token.startsWith('**')) parts.push(<strong key={`${keyPrefix}-${key++}`}>{token.slice(2,-2)}</strong>)
    else parts.push(<em key={`${keyPrefix}-${key++}`}>{token.slice(1,-1)}</em>)
    last = m.index + token.length
  }
  if (last < rest.length) parts.push(rest.slice(last))
  return parts.length ? parts : text
}

function MathView({ tex, display }) {
  return <Suspense fallback={display ? <div className="math-block">{tex}</div> : <span className="math">{tex}</span>}>
    <MathSpan tex={tex} display={display} />
  </Suspense>
}

function CodeBlock({ code, lang }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try { await navigator.clipboard?.writeText(code); setCopied(true); setTimeout(() => setCopied(false), 1200) } catch {}
  }
  return <div className="code-block-wrap" dir="ltr">
    <div className="code-block-bar"><span>{lang || 'Code'}</span><button type="button" className="code-copy" onClick={copy}>{copied ? 'Copied' : 'Copy'}</button></div>
    <pre className="code-block"><code>{code}</code></pre>
  </div>
}

function SourceReferences({ sources, sourceQuote, courseTitle, lang = 'en' }) {
  const s = uiText(lang)
  const items = (sources || []).filter((source) => source.excerpt || source.source_quote)
  const resolved = items.length ? items : (sourceQuote ? [{ excerpt: sourceQuote, course_title: courseTitle }] : [])
  if (!resolved.length) return null
  return <div className="source-refs" aria-label={s.sourceReference}>
    {resolved.map((source, index) => {
      const unitWord = source.unit === 'slide' ? s.unitSlide
        : source.unit === 'sheet' ? s.unitSheet
          : source.unit === 'section' ? s.unitSection : s.page
      const label = [
        source.course_title || courseTitle,
        source.chapter,
        source.page ? `${unitWord} ${source.page}` : null,
        source.row ? `${s.rowLabel} ${source.row}` : null,
        source.ref,
      ].filter(Boolean).join(' · ') || s.sourceReference
      return <details className="source-ref" key={`${source.ref || 'source'}-${index}`}>
        <summary><BookOpen size={14} /> {label}</summary>
        <blockquote>{(source.excerpt || source.source_quote || '').replaceAll('\f', ' ')}</blockquote>
      </details>
    })}
  </div>
}

function WebSources({ sources, lang = 'en' }) {
  const valid = (sources || []).filter((source) => source.url)
  if (!valid.length) return null
  return <div className="web-sources">
    <strong>{uiText(lang).webSources}</strong>
    <ul>{valid.map((source, index) => <li key={`${source.url}-${index}`}>
      <a href={source.url} target="_blank" rel="noreferrer noopener">{source.title || source.domain || source.url}</a>
      {source.domain ? <small>{source.domain}</small> : null}
      {source.snippet ? <span>{source.snippet}</span> : null}
    </li>)}</ul>
  </div>
}

function BasisBadge({ basis, lang = 'en' }) {
  if (!basis) return null
  const s = uiText(lang)
  const labels = { course: s.basisCourse, general: s.basisGeneral, web: s.basisWeb, mixed: s.basisMixed }
  const key = ({ course: 'course', general: 'general', web: 'web', mixed: 'mixed' })[basis]
  return key ? <span className={`basis-badge basis-${basis}`}>{labels[key]}</span> : null
}

function RichText({ text, lang = 'en' }) {
  const content = String(text || '').replace(/\r\n/g, '\n').trim()
  if (!content) return null
  const parts = content.split(/(```[\s\S]*?```|```[\s\S]*$)/g).filter(Boolean)
  const blocks = []
  for (const part of parts) {
    if (part.startsWith('```')) {
      const langMatch = part.match(/^```([a-zA-Z0-9_-]*)/)
      const code = part.replace(/^```[a-zA-Z0-9_-]*\n?/, '').replace(/```$/, '').replace(/\n$/, '')
      blocks.push({ type: 'code', code, lang: langMatch?.[1] || '' })
    } else {
      part.split(/\n\n+/).map(b => b.trim()).filter(Boolean).forEach(b => blocks.push({ type: 'text', text: b }))
    }
  }
  return <div className="rich-text">
    {blocks.map((block, i) => {
      if (block.type === 'code') return <CodeBlock key={i} code={block.code} lang={block.lang} />
      const lines = block.text.split('\n')
      if (block.text.startsWith('$$') && block.text.endsWith('$$') && block.text.length > 4) return <MathView key={i} display tex={block.text.slice(2,-2).trim()} />
      const takeaway = block.text.match(/^(?:\*\*)?Key takeaway:?(?:\*\*)?\s*(.*)$/is)
      if (takeaway) return <div key={i} className="takeaway"><strong>{uiText(lang).keyTakeaway}</strong><p>{renderInline(takeaway[1].trim(), `${i}`)}</p></div>
      const isTable = lines.length >= 2 && lines[0].includes('|') && lines[1].includes('|')
      if (isTable) {
        const rows = lines.filter(l => l.trim().includes('|')).map(l => l.split('|').map(c => c.trim()).filter((c, idx, arr) => !(idx === 0 && c === '') && !(idx === arr.length - 1 && c === '')))
        const clean = rows.filter(r => !r.every(c => /^:?-{2,}:?$/.test(c)))
        if (clean.length >= 2) return <div key={i} className="table-wrap"><table className="rich-table"><thead><tr>{clean[0].map((c,j)=><th key={j}>{renderInline(c,`${i}h${j}`)}</th>)}</tr></thead><tbody>{clean.slice(1).map((r,ri)=><tr key={ri}>{r.map((c,j)=><td key={j}>{renderInline(c,`${i}${ri}${j}`)}</td>)}</tr>)}</tbody></table></div>
      }
      // Heading/paragraph lines followed by a table in the same block
      // (models often emit single newlines): render the lead-in, then the table.
      const tableStart = lines.findIndex((l, idx) => idx + 1 < lines.length && l.includes('|') && lines[idx + 1].includes('|') && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[idx + 1]) && lines[idx + 1].includes('-'))
      if (tableStart > 0) {
        const lead = lines.slice(0, tableStart)
        const tableLines = []
        for (let j = tableStart; j < lines.length; j++) { if (!lines[j].includes('|')) break; tableLines.push(lines[j]) }
        const rows = tableLines.map(l => l.split('|').map(c => c.trim()).filter((c, idx, arr) => !(idx === 0 && c === '') && !(idx === arr.length - 1 && c === '')))
        const clean = rows.filter(r => !r.every(c => /^:?-{2,}:?$/.test(c)))
        if (clean.length >= 2) {
          return <div key={i}>
            {lead.map((line, j) => /^#{1,3}\s+/.test(line)
              ? <h4 key={`lead${j}`}>{renderInline(line.replace(/^#{1,3}\s+/, ''), `${i}lead${j}`)}</h4>
              : <p key={`lead${j}`}>{renderInline(line, `${i}lead${j}`)}</p>)}
            <div className="table-wrap"><table className="rich-table"><thead><tr>{clean[0].map((c,j)=><th key={j}>{renderInline(c,`${i}h${j}`)}</th>)}</tr></thead><tbody>{clean.slice(1).map((r,ri)=><tr key={ri}>{r.map((c,j)=><td key={j}>{renderInline(c,`${i}${ri}${j}`)}</td>)}</tr>)}</tbody></table></div>
          </div>
        }
      }
      if (lines.every(l => /^[-*]\s+/.test(l))) return <ul key={i}>{lines.map((l, j) => <li key={j}>{renderInline(l.replace(/^[-*]\s+/, ''), `${i}-${j}`)}</li>)}</ul>
      if (lines.every(l => /^\d+\.\s+/.test(l))) return <ol key={i}>{lines.map((l, j) => <li key={j}>{renderInline(l.replace(/^\d+\.\s+/, ''), `${i}-${j}`)}</li>)}</ol>
      if (/^#{1,3}\s+/.test(block.text)) {
        const level = (block.text.match(/^#{1,3}/)[0].length)
        const txt = block.text.replace(/^#{1,3}\s+/, '')
        const Tag = level === 1 ? 'h4' : level === 2 ? 'h4' : 'h5'
        return <Tag key={i}>{renderInline(txt, `${i}`)}</Tag>
      }
      if (lines.every(l => /^>\s?/.test(l))) return <blockquote key={i} className="rich-quote">{lines.map((l,j)=><p key={j}>{renderInline(l.replace(/^>\s?/,''),`${i}-${j}`)}</p>)}</blockquote>
      return <p key={i}>{lines.map((line, j) => <span key={j}>{renderInline(line, `${i}-${j}`)}{j < lines.length - 1 ? <br /> : null}</span>)}</p>
    })}
  </div>
}

function AuthScreen({ onAuth, notify, busy, notice = null, themeIsDark = false, onCycleTheme }) {
  const authLang = (typeof navigator !== 'undefined' && navigator.language || 'en').toLowerCase()
  const tr3 = (en, fr, ar) => (authLang.startsWith('fr') ? fr : authLang.startsWith('ar') ? ar : en)
  const [register, setRegister] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const submitInFlight = useRef(false)
  const submit = async (event) => {
    event.preventDefault()
    // Single-flight: a second submit while the first is in flight posts
    // duplicate credentials; after a successful register the login()
    // call rotates the CSRF token, so the duplicate fails with a 403
    // (observed in production logs, 2026-12-14).
    if (submitInFlight.current) return
    submitInFlight.current = true
    setSubmitting(true)
    try {
      await onAuth(register ? '/auth/register/' : '/auth/login/', { username: username.replace(/[\u200B-\u200F\uFEFF\u2060\u00AD]/g, '').trim(), password })
    } finally {
      submitInFlight.current = false
      setSubmitting(false)
    }
  }
  return <div className="auth-shell">
    {onCycleTheme && <button type="button" className="icon-button theme-toggle-public" aria-label={tr3('Toggle theme', 'Changer de thème', 'تبديل المظهر')} title={tr3('Toggle theme', 'Changer de thème', 'تبديل المظهر')} onClick={onCycleTheme}>{themeIsDark ? <Sun size={18} /> : <Moon size={18} />}</button>}
    <aside className="auth-visual" aria-hidden="true">
      <Brand />
      <div className="auth-visual-content">
        <span className="eyebrow">{tr3('A SMARTER WAY TO STUDY', 'UNE MEILLEURE FAÇON D’ÉTUDIER', 'طريقة أذكى للدراسة')}</span>
        <h1>{tr3('Make every study session', 'Faites compter chaque session', 'اجعل كل جلسة دراسة')} <em>{tr3('count.', 'd’étude.', 'مهمة.')}</em></h1>
        <p>{tr3('Your courses, your questions, your progress — all in one focused learning space.', 'Vos cours, vos questions, votre progression — dans un seul espace concentré.', 'مقرراتك وأسئلتك وتقدمك — في فضاء تعليمي واحد مركز.')}</p>
        <div className="orbit-art"><div className="orbit orbit-one" /><div className="orbit orbit-two" />
          <div className="orbit-core"><BookOpen size={50} /></div>
          <span className="orbit-dot dot-one"><Sparkles size={20} /></span>
          <span className="orbit-dot dot-two"><Target size={20} /></span>
          <span className="orbit-dot dot-three"><Trophy size={20} /></span></div>
      </div>
      <span className="auth-caption">{tr3('LEARN WITH DIRECTION. GROW WITH PURPOSE.', 'APPRENDRE AVEC DIRECTION. PROGRESSER AVEC BUT.', 'تعلّم باتجاه. تقدّم بهدف.')}</span>
    </aside>
    <main className="auth-form-area" id="main">
      {notice}
      <div className="auth-mobile-logo"><Brand /></div>
      <div className="auth-card">
        <div className="auth-icon"><GraduationCap size={26} /></div>
        <span className="eyebrow">{tr3('YOUR LEARNING JOURNEY STARTS HERE', 'VOTRE PARCOURS COMMENCE ICI', 'رحلتك التعليمية تبدأ هنا')}</span>
        <h2>{register ? tr3('Create your account', 'Créez votre compte', 'أنشئ حسابك') : tr3('Welcome back', 'Bon retour', 'مرحباً بعودتك')}</h2>
        <p className="muted">{register ? tr3('A better way to understand, remember and grow.', 'Une meilleure façon de comprendre, retenir et progresser.', 'طريقة أفضل للفهم والتذكر والنمو.') : tr3('Pick up right where your curiosity left off.', 'Reprenez là où votre curiosité s’était arrêtée.', 'تابع من حيث توقفت فضولك.')}</p>
        <form onSubmit={submit} className="stack top-gap">
          <label htmlFor="auth-name">{tr3('Username', 'Nom d’utilisateur', 'اسم المستخدم')}</label>
          <input id="auth-name" required autoComplete="username" minLength={3} maxLength={50} value={username}
            onChange={(e) => setUsername(e.target.value)} placeholder={tr3('Your username', 'Votre nom d’utilisateur', 'اسم المستخدم')} />
          <label htmlFor="auth-password">{tr3('Password', 'Mot de passe', 'كلمة المرور')}</label>
          <input id="auth-password" required type="password" autoComplete={register ? 'new-password' : 'current-password'}
            value={password} onChange={(e) => setPassword(e.target.value)}
            placeholder={register ? tr3('At least 8 characters', 'Au moins 8 caractères', '8 أحرف على الأقل') : tr3('Enter your password', 'Entrez votre mot de passe', 'أدخل كلمة المرور')} />
          <button type="submit" disabled={submitting || busy} className="button primary full big">{register ? tr3('Create account', 'Créer un compte', 'أنشئ حساباً') : tr3('Sign in', 'Se connecter', 'تسجيل الدخول')} <ArrowRight size={17} /></button>
        </form>
        <p className="auth-switch">{register ? tr3('Already have an account?', 'Vous avez déjà un compte ?', 'لديك حساب بالفعل؟') : tr3('New to StudyPilot?', 'Nouveau sur StudyPilot ?', 'جديد في StudyPilot؟')}{' '}
          <button type="button" className="text-button" onClick={() => setRegister(!register)}>
            {register ? tr3('Sign in', 'Se connecter', 'تسجيل الدخول') : tr3('Create an account', 'Créer un compte', 'أنشئ حساباً')}</button></p>
      </div>
      <p className="auth-foot">{tr3('Built with StudyPilot.', 'Conçu avec StudyPilot.', 'صُنع بـ StudyPilot.')}</p>
    </main>
  </div>
}

const SUBJECT_LABELS_FR = { Mathematics: 'Mathématiques', Science: 'Sciences', History: 'Histoire', Languages: 'Langues', Technology: 'Technologie', Business: 'Économie', Arts: 'Arts', Other: 'Autre' }
const SUBJECT_LABELS_AR = { Mathematics: 'الرياضيات', Science: 'العلوم', History: 'التاريخ', Languages: 'اللغات', Technology: 'التقنية', Business: 'الأعمال', Arts: 'الفنون', Other: 'أخرى' }
function Onboarding({ user, save, busy, notice = null, lang = 'en', themeIsDark = false, onCycleTheme }) {
  const tr3 = (en, fr, ar) => (lang === 'fr' ? fr : lang === 'ar' ? ar : en)
  const [step, setStep] = useState(0)
  const [goals, setGoals] = useState(user.goals || '')
  const [language, setLanguage] = useState(user.language || 'en')
  const [chosen, setChosen] = useState(user.subjects || [])
  const [minutes, setMinutes] = useState(user.study_minutes || 30)
  const toggle = (subject) => setChosen((current) => current.includes(subject)
    ? current.filter((item) => item !== subject) : [...current, subject])
  // iOS Safari scroll freeze (2026-12-15, persists on the Subjects step):
  // advancing while the keyboard is still up leaves the new step
  // unscrollable on FIRST entry (Back+forward, keyboard closed, works).
  // Blurring and unmounting the focused field plus resetting scroll in
  // the same tick races iOS keyboard dismissal. Release focus, clear any
  // inherited scroll lock, wait for the keyboard to finish dismissing,
  // and only then switch steps (effect below resets scroll to top).
  const leavingRef = useRef(false)
  const [leaving, setLeaving] = useState(false)
  useEffect(() => { window.scrollTo(0, 0) }, [step])
  const leaveStep = (action) => {
    if (leavingRef.current) return
    leavingRef.current = true
    setLeaving(true)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
    document.body.style.overflow = ''
    document.documentElement.style.overflow = ''
    setTimeout(() => {
      action()
      leavingRef.current = false
      setLeaving(false)
    }, 300)
  }
  const goStep = (next) => leaveStep(() => setStep(next))
  return <div className="onboarding-shell" id="main">
    <header className="onboarding-header"><Brand lang={lang} /><span>{tr3('YOUR SPACE, YOUR PACE', 'VOTRE ESPACE, VOTRE RYTHME', 'مساحتك، إيقاعك')}</span>{onCycleTheme && <button type="button" className="icon-button theme-toggle-public" aria-label={tr3('Toggle theme', 'Changer de thème', 'تبديل المظهر')} title={tr3('Toggle theme', 'Changer de thème', 'تبديل المظهر')} onClick={onCycleTheme}>{themeIsDark ? <Sun size={18} /> : <Moon size={18} />}</button>}</header>
    <main className="onboarding-card">
      {notice}
      <div className="step-dots" aria-label={`${tr3('Onboarding step', 'Étape d’introduction', 'خطوة الإعداد')} ${step + 1} ${tr3('of', 'sur', 'من')} 4`}>
        {[0, 1, 2, 3].map((item) => <span key={item} className={item <= step ? 'active' : ''} />)}
      </div>
      {step < 4 && <p className="muted centered" style={{marginBottom: '12px'}}>
        {tr3('Step', 'Étape', 'الخطوة')} {step + 1} {tr3('of', 'sur', 'من')} 4
      </p>}
      {step === 0 && <div className="onboarding-body">
        <div className="onboarding-illustration"><Sparkles size={44} /><span className="illustration-ring" /></div>
        <span className="eyebrow">{tr3('WELCOME TO STUDYPILOT', 'BIENVENUE SUR STUDYPILOT', 'مرحباً بك في StudyPilot')}</span>
        <h1>{tr3('Great things start with', 'Les grandes choses commencent par', 'الأشياء العظيمة تبدأ بـ')} <em>{tr3('a plan.', 'un plan.', 'خطة.')}</em></h1>
        <p>{tr3(`Hi ${user.username}! In just a few steps, we'll shape a learning space that feels like yours. No pressure — just progress.`, `Bonjour ${user.username} ! En quelques étapes, nous allons créer un espace d’apprentissage à votre image. Sans pression — juste des progrès.`, `مرحباً ${user.username}! في خطوات قليلة، سنصمم مساحة تعلم تناسبك. دون ضغط — فقط تقدم.`)}</p>
      </div>}
      {step === 1 && <div className="onboarding-body">
        <div className="onboarding-illustration"><Target size={42} /></div>
        <span className="eyebrow">{tr3('STEP 01 / YOUR DIRECTION', 'ÉTAPE 01 / VOTRE OBJECTIF', 'الخطوة 01 / اتجاهك')}</span><h1>{tr3('What are you', 'Quel est', 'ما الذي')} <em>{tr3('working toward?', 'votre objectif ?', 'تسعى إليه؟')}</em></h1>
        <p>{tr3('Your goal gives meaning to every study session.', 'Votre objectif donne du sens à chaque session d’étude.', 'هدفك يعطي معنى لكل جلسة دراسة.')}</p>
        <label htmlFor="learning-goals">{tr3('Your learning goals', 'Vos objectifs d’apprentissage', 'أهدافك التعليمية')}</label>
        <textarea id="learning-goals" rows="4" maxLength={500} value={goals} onChange={(e) => setGoals(e.target.value)}
          placeholder={tr3('e.g. Prepare for my final exams, understand biology better...', 'ex. Préparer mes examens finaux, mieux comprendre la biologie...', 'مثال: التحضير للامتحانات النهائية، فهم الأحياء بشكل أفضل...')} />
      </div>}
      {step === 2 && <div className="onboarding-body">
        <div className="onboarding-illustration"><BookOpen size={42} /></div>
        <span className="eyebrow">{tr3('STEP 02 / YOUR INTERESTS', 'ÉTAPE 02 / VOS CENTRES D’INTÉRÊT', 'الخطوة 02 / اهتماماتك')}</span><h1>{tr3('What lights up', 'Qu’est-ce qui éveille', 'ما الذي يثير')} <em>{tr3('your curiosity?', 'votre curiosité ?', 'فضولك؟')}</em></h1>
        <p>{tr3('Pick the subjects you\'re most excited to explore.', 'Choisissez les matières qui vous passionnent le plus.', 'اختر المواد التي تتحمس لها أكثر.')}</p>
        <fieldset className="subject-grid"><legend>{tr3('Subjects of interest', 'Matières d’intérêt', 'المواد المفضلة')}</legend>
          {subjects.map((subject) => <label key={subject} className={`subject-choice ${chosen.includes(subject) ? 'selected' : ''}`}>
            <input type="checkbox" checked={chosen.includes(subject)} onChange={() => toggle(subject)} />{tr3(subject, SUBJECT_LABELS_FR[subject] || subject, SUBJECT_LABELS_AR[subject] || subject)}
            {chosen.includes(subject) && <Check size={16} />}</label>)}
        </fieldset>
      </div>}
      {step === 3 && <div className="onboarding-body">
        <div className="onboarding-illustration"><Clock3 size={42} /></div>
        <span className="eyebrow">{tr3('STEP 03 / YOUR ROUTINE', 'ÉTAPE 03 / VOTRE RYTHME', 'الخطوة 03 / روتينك')}</span><h1>{tr3('Let\'s find your', 'Trouvons votre', 'لنجد')} <em>{tr3('rhythm.', 'rythme.', 'إيقاعك.')}</em></h1>
        <p>{tr3('Small, consistent steps make the biggest difference.', 'De petits pas réguliers font la plus grande différence.', 'الخطوات الصغيرة المنتظمة تصنع أكبر فرق.')}</p>
        <div className="onboarding-fields">
          <label htmlFor="study-language">{tr3('Preferred language', 'Langue préférée', 'اللغة المفضلة')}</label>
          <select id="study-language" value={language} onChange={(e) => setLanguage(e.target.value)}>
            <option value="en">English</option><option value="fr">Français</option><option value="ar">العربية</option>
          </select>
          <label htmlFor="study-minutes">{tr3('Time available each day', 'Temps disponible chaque jour', 'الوقت المتاح كل يوم')}</label>
          <select id="study-minutes" value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
            {[15, 30, 45, 60, 90, 120, 180].map((value) => <option key={value} value={value}>{value} {tr3('minutes', 'minutes', 'دقيقة')}</option>)}
          </select>
        </div>
      </div>}
      <div className="onboarding-actions">
        {step > 0 && <button className="text-button" disabled={leaving} onClick={() => goStep(step - 1)}><ArrowLeft size={16} /> {tr3('Back', 'Retour', 'رجوع')}</button>}
        <button className="button primary" disabled={leaving || (step === 1 && !goals.trim())}
          onClick={() => step < 3 ? goStep(step + 1) : leaveStep(() => save({ goals, language, subjects: chosen, study_minutes: minutes }))}>
          {step === 3 ? tr3('Open my dashboard', 'Ouvrir mon tableau de bord', 'افتح لوحة التحكم') : step === 0 ? tr3("Let's begin", 'Commençons', 'لنبدأ') : tr3('Continue', 'Continuer', 'متابعة')} <ArrowRight size={16} />
        </button>
      </div>
    </main>
    <p className="muted centered">{tr3('You can change your preferences anytime.', 'Vous pourrez modifier vos préférences à tout moment.', 'يمكنك تغيير تفضيلاتك في أي وقت.')}</p>
  </div>
}

function StatCard({ icon: Icon, label, value, detail, tone }) {
  return <div className={`stat-card ${tone || ''}`}><span className="stat-icon"><Icon size={21} /></span>
    <div><span className="stat-value">{value}</span><span className="stat-label">{label}</span>
      {detail && <span className="stat-detail">{detail}</span>}</div></div>
}

function Dashboard({ data, onNavigate, onCourse, onMistakes, onLanguageChange }) {
  const stats = data?.stats || {}
  const profile = data?.profile || {}
  const first = (profile.username || 'Student').split(' ')[0]
  const recent = data?.recent_courses?.[0]
  const hasCourses = (stats.courses || 0) > 0 || (data?.recent_courses?.length || 0) > 0
  const isNew = !hasCourses && (stats.quizzes_completed || 0) === 0
  const lang = profile.language || 'en'
  const hello = lang === 'ar' ? `مرحبًا ${first}` : lang === 'fr' ? `Bonjour ${first}` : `Welcome back, ${first}`
  const newTitle = lang === 'ar' ? 'فصلك التالي يبدأ هنا' : lang === 'fr' ? 'Votre prochain chapitre commence ici' : 'Your next chapter starts here'
  const overviewPct = stats.quizzes_completed ? (stats.accuracy || 0) : (stats.xp || 0) % 100
  const overviewLabel = stats.quizzes_completed
    ? (lang === 'ar' ? 'دقة الاختبارات' : lang === 'fr' ? 'Précision quiz' : 'Quiz accuracy')
    : (lang === 'ar' ? 'تقدم المستوى' : lang === 'fr' ? 'Progression niveau' : 'Level progress')
  const ring = 2 * Math.PI * 42
  const coursesLabel = lang === 'ar' ? 'دورات' : lang === 'fr' ? 'Cours' : 'Courses'
  const tr = (en, fr, ar) => lang === 'ar' ? ar : lang === 'fr' ? fr : en
  const streakLabel = lang === 'ar' ? 'أيام متتالية' : lang === 'fr' ? 'Jours de suite' : 'Day streak'
  const resultByTitle = {}
  ;(data?.recent_results || []).forEach((r) => { resultByTitle[r.course_title] = r })
  const tasks = (data?.recent_courses || []).slice(0, 4).map((c) => {
    const r = resultByTitle[c.title]
    if (!r) return { id: c.id, title: tr(`Take your first quiz: ${c.title}`, `Faites votre premier quiz : ${c.title}`, `أكمل أول اختبار: ${c.title}`), detail: tr('Not practiced yet', 'Pas encore pratiqué', 'لم يتم التدرب بعد'), pill: 'New', pillClass: 'pill-new' }
    if (r.correct < r.total) return { id: c.id, attemptId: r.id, title: tr(`Review your mistakes: ${c.title}`, `Revoir vos erreurs : ${c.title}`, `راجع أخطاءك: ${c.title}`), detail: `Last quiz ${r.correct}/${r.total}`, pill: 'Review', pillClass: 'pill-review' }
    return { id: c.id, title: tr(`Practice more: ${c.title}`, `Continuez à pratiquer : ${c.title}`, `تابع التدرب: ${c.title}`), detail: tr(`Last quiz ${r.correct}/${r.total}`, `Dernier quiz ${r.correct}/${r.total}`, `آخر اختبار ${r.correct}/${r.total}`), pill: 'Strong', pillClass: 'pill-ok' }
  })
  return <div className="dashboard-dark">
    <div className="welcome-banner">
      <div><span className="eyebrow">{tr('YOUR LEARNING SPACE', 'VOTRE ESPACE D\u2019APPRENTISSAGE', 'مساحة التعلم الخاصة بك')}</span>
        <h2>{isNew ? newTitle : hello}</h2>
        <p>{profile.goals || 'Every great result starts with a small step. Make today count.'}</p>
        <div className="hero-pills">
          <span className="hero-pill"><BookOpen size={16} /> {stats.courses || 0} {coursesLabel}</span>
          <span className="hero-pill"><FileQuestion size={16} /> {stats.quizzes_completed || 0} {lang === 'ar' ? 'اختبارات' : lang === 'fr' ? 'Quiz terminés' : 'Quizzes done'}</span>
          <span className="hero-pill"><Target size={16} /> {stats.accuracy || 0}% {lang === 'ar' ? 'الدقة' : lang === 'fr' ? 'Précision' : 'Accuracy'}</span>
          <span className="hero-pill"><Flame size={16} /> {stats.streak || 0} {streakLabel}</span>
          <span className="hero-pill"><Sparkles size={16} /> {stats.xp || 0} XP</span>
        </div>
      </div>
      <div className="welcome-art" aria-hidden="true"><span className="welcome-art-ring" /><GraduationCap size={96} strokeWidth={1.1} /></div>
    </div>
    <div className="dash-actions">
      <section className="dash-action">
        <span className="dash-action-icon ia-blue"><BookOpen size={24} /></span>
        <h3>{tr('Continue Learning', 'Continuer à apprendre', 'متابعة التعلم')}</h3>
        <p>{tr('Jump back to your last course or lesson.', 'Reprenez votre dernier cours.', 'ارجع إلى آخر مقرر أو درس.')}</p>
        <button className="button cyan-primary" onClick={() => recent ? onCourse(recent.id) : onNavigate('courses')}>{tr('Continue learning', 'Continuer à apprendre', 'متابعة التعلم')} <ArrowRight size={16} /></button>
      </section>
      <section className="dash-action">
        <span className="dash-action-icon ia-teal"><Target size={24} /></span>
        <h3>{tr('Practice with Quiz', 'Entraînement quiz', 'التدرب بالاختبار')}</h3>
        <p>{tr('Test your understanding and strengthen your knowledge.', 'Testez votre compréhension et consolidez vos acquis.', 'اختبر فهمك وعزّز معرفتك.')}</p>
        <button className="button outline-light" onClick={() => recent ? onCourse(recent.id, 2) : onNavigate('courses')}><FileQuestion size={16} /> {tr('Practice with a quiz', 'Entraînement quiz', 'التدرب بالاختبار')}</button>
      </section>
      <section className="dash-action">
        <span className="dash-action-icon ia-violet"><MessageCircle size={24} /></span>
        <h3>{tr('Ask Your AI Tutor', 'Demandez à votre tuteur IA', 'اسأل معلمك الذكي')}</h3>
        <p>{tr('Get clear explanations, examples, and personalized help.', "Des explications claires, des exemples et une aide personnalisée.", 'احصل على شرح واضح وأمثلة ومساعدة مخصصة.')}</p>
        <button className="button outline-light" onClick={() => recent ? onCourse(recent.id, 3) : onNavigate('courses')}><MessageCircle size={16} /> {tr('Ask your AI tutor', 'Demander au tuteur IA', 'اسأل معلمك الذكي')}</button>
      </section>
    </div>
    <div className="dash-grid">
      <section className="dark-card">
        <div className="card-heading"><div><span className="eyebrow">{tr('AT A GLANCE', 'EN UN COUP D\u0152IL', 'بنظرة سريعة')}</span><h3>{tr('Your Progress', 'Votre progression', 'تقدمك')}</h3></div>
          <button className="dash-link" onClick={() => onNavigate('progress')}>{tr('View full progress', 'Voir le détail', 'عرض التفاصيل')} <ArrowRight size={15} /></button></div>
        <div className="donut-wrap">
          <div className="donut" role="img" aria-label={`${overviewPct}% ${overviewLabel}`}>
            <svg viewBox="0 0 100 100" width="118" height="118">
              <circle cx="50" cy="50" r="42" fill="none" stroke="#1d3468" strokeWidth="10" />
              <circle cx="50" cy="50" r="42" fill="none" stroke="#22d3ee" strokeWidth="10" strokeLinecap="round"
                strokeDasharray={`${ring}`} strokeDashoffset={`${ring - (ring * Math.max(0, Math.min(100, overviewPct))) / 100}`}
                transform="rotate(-90 50 50)" />
            </svg>
            <div className="donut-center"><strong>{overviewPct}%</strong><small>{overviewLabel}</small></div>
          </div>
          <div className="progress-stats">
            <div><BookOpen size={18} className="ps-blue" /><span><strong>{stats.courses || 0}</strong><small>{coursesLabel}</small></span></div>
            <div><Target size={18} className="ps-teal" /><span><strong>{stats.quizzes_completed || 0}</strong><small>{stats.quizzes_completed ? tr('Quizzes completed', 'Quiz terminés', 'اختبارات مكتملة') : tr('Take your first quiz', 'Faites votre premier quiz', 'أكمل أول اختبار')}</small></span></div>
            <div><Sparkles size={18} className="ps-gold" /><span><strong>{stats.xp || 0}</strong><small>{tr(`Total XP · Level ${stats.level || 1}`, `XP total · Niveau ${stats.level || 1}`, `مجموع النقاط · المستوى ${stats.level || 1}`)}</small></span></div>
            <div><Flame size={18} className="ps-orange" /><span><strong>{stats.streak || 0}</strong><small>{streakLabel}</small></span></div>
          </div>
        </div>
      </section>
      <section className="surface inner-card">
        <div className="card-heading"><div><span className="eyebrow">{tr('STAY ON TRACK', 'RESTEZ SUR LA VOIE', 'ابقَ على المسار')}</span><h3>{tr('Upcoming Study Tasks', 'Tâches à venir', 'مهام قادمة')}</h3></div>
          <button className="link-arrow" onClick={() => onNavigate('plan')}>{tr('View plan', 'Voir le plan', 'عرض الخطة')} <ArrowRight size={15} /></button></div>
        {tasks.length ? <div className="tasks-list">{tasks.map((task) => <button key={task.id} className="task-row" onClick={() => task.attemptId && onMistakes ? onMistakes(task.id, task.attemptId) : onCourse(task.id, 2)}>
          <span className="task-box" aria-hidden="true" />
          <span className="task-text"><strong>{task.title}</strong>{task.detail && <small>{task.detail}</small>}</span>
          <span className={`task-pill ${task.pillClass}`}>{task.pill === 'New' ? tr('New', 'Nouveau', 'جديد') : task.pill === 'Review' ? tr('Review', 'Révision', 'مراجعة') : tr('Strong', 'Solide', 'قوي')}</span></button>)}</div>
          : <div className="empty-small"><Target size={25} /><p>{tr('No tasks yet. Add a course and take a quiz to get personalized tasks.', 'Pas encore de tâches. Ajoutez un cours et faites un quiz pour obtenir des tâches personnalisées.', 'لا مهام بعد. أضف مقرراً وأكمل اختباراً للحصول على مهام مخصصة.')}</p>
            <button className="button outline" onClick={() => onNavigate('courses')}>{tr('Add a course', 'Ajouter un cours', 'إضافة مقرر')}</button></div>}
      </section>
    </div>
    <div className="dash-grid">
      <section className="surface inner-card">
        <div className="card-heading"><div><span className="eyebrow">{tr('PICK UP WHERE YOU LEFT OFF', 'REPRENEZ OÙ VOUS ÉTIEZ', 'تابع من حيث توقفت')}</span><h3>{tr('Recent courses', 'Cours récents', 'المقررات الأخيرة')}</h3></div>
          <button className="link-arrow" onClick={() => onNavigate('courses')}>{tr('View all courses', 'Voir tous les cours', 'عرض كل المقررات')} <ArrowRight size={15} /></button></div>
        {data?.recent_courses?.length ? data.recent_courses.map((course) =>
          <button className="course-row" key={course.id} onClick={() => onCourse(course.id)}>
            <span className="course-row-icon"><BookOpen size={20} /></span>
            <span className="course-row-text"><strong>{course.title}</strong><small>{course.summary?.slice(0, 90) || tr('Ready to explore', 'Prêt à explorer', 'جاهز للاستكشاف')}</small></span>
            <ArrowRight size={17} /></button>) : <div className="empty-small"><BookOpen size={25} /><p>{tr('No courses yet. Upload a PDF to get started.', 'Pas encore de cours. Importez un PDF pour commencer.', 'لا مقررات بعد. ارفع ملف PDF للبدء.')}</p>
              <button className="button outline" onClick={() => onNavigate('courses')}>{tr('Add a course', 'Ajouter un cours', 'إضافة مقرر')}</button></div>}
      </section>
      <section className="dark-card dna-card">
        <div className="card-heading"><div><span className="eyebrow">{tr('KNOWLEDGE DNA', 'ADN DES CONNAISSANCES', 'خريطة المعرفة')}</span><h3>{tr('Your understanding', 'Votre compréhension', 'فهمك')}</h3></div></div>
        <div className="dna-card-body">
          <svg className="dna-graph" viewBox="0 0 120 100" width="118" height="98" aria-hidden="true">
            <line x1="60" y1="50" x2="20" y2="22" stroke="#2f7bff" strokeWidth="2" />
            <line x1="60" y1="50" x2="100" y2="22" stroke="#2f7bff" strokeWidth="2" />
            <line x1="60" y1="50" x2="18" y2="78" stroke="#2f7bff" strokeWidth="2" />
            <line x1="60" y1="50" x2="102" y2="80" stroke="#2f7bff" strokeWidth="2" />
            <circle cx="20" cy="22" r="9" fill="#38bdf8" /><circle cx="100" cy="22" r="9" fill="#38bdf8" />
            <circle cx="18" cy="78" r="9" fill="#38bdf8" /><circle cx="102" cy="80" r="9" fill="#38bdf8" />
            <circle cx="60" cy="50" r="15" fill="#2563eb" stroke="#22d3ee" strokeWidth="2" />
          </svg>
          <div>
            <p className="muted">{recent ? tr(`Map concepts and evidence-based mastery for ${recent.title}.`, `Cartographiez les concepts et la maîtrise pour ${recent.title}.`, `خريطة المفاهيم وإتقان الأدلة لـ ${recent.title}.`) : tr('Generate a concept map inside a course to see what you know and what needs practice.', 'Générez une carte de concepts dans un cours pour voir ce que vous savez et ce qu’il faut pratiquer.', 'أنشئ خريطة مفاهيم داخل مقرر لترى ما تعرفه وما يحتاج إلى تدريب.')}</p>
            <button className="button cyan-primary small" onClick={() => recent ? onCourse(recent.id, 4) : onNavigate('courses')}><Brain size={16} /> {tr('Open Knowledge DNA', 'Ouvrir la carte des connaissances', 'افتح خريطة المعرفة')}</button>
          </div>
        </div>
        <div className="dna-legend">
          <span><i className="dot-ok" /> {tr('Consistent practice (≥ 80%)', 'Pratique régulière (≥ 80 %)', 'ممارسة منتظمة (≥ 80٪)')}</span>
          <span><i className="dot-dev" /> {tr('Developing (60–79%)', 'En développement (60–79 %)', 'قيد التطوير (60–79٪)')}</span>
          <span><i className="dot-need" /> {tr('Needs practice (< 60%)', 'À pratiquer (< 60 %)', 'يحتاج إلى تدريب (< 60٪)')}</span>
          <span><i className="dot-none" /> {tr('Unassessed', 'Non évalué', 'غير مقيّم')}</span>
        </div>
      </section>
    </div>
    <section className="surface inner-card top-gap">
      <div className="card-heading"><div><span className="eyebrow">{tr('SMALL WINS ADD UP', 'LES PETITES VICTOIRES COMPTENT', 'الانتصارات الصغيرة تتراكم')}</span><h3>{tr('Your achievements', 'Vos réussites', 'إنجازاتك')}</h3></div><Award size={21} className="muted" /></div>
      {stats.badges?.length ? <div className="badge-list achieve-row">{stats.badges.slice(0, 3).map((badge) =>
        <div key={badge.id} className="badge-row"><span className="badge-icon"><Trophy size={19} /></span>
          <span><strong>{badge.label}</strong><small>{badge.description}</small></span></div>)}</div>
        : <div className="empty-small"><Trophy size={26} /><p>{tr('Your first badge is waiting. Analyze a course to earn it!', 'Votre premier badge vous attend. Analysez un cours pour l’obtenir !', 'شارتك الأولى بانتظارك. حلّل مقرراً للحصول عليها!')}</p></div>}
      <button className="link-arrow lower-link" onClick={() => onNavigate('progress')}>{tr('See all achievements', 'Voir toutes mes réussites', 'عرض كل إنجازاتي')} <ArrowRight size={15} /></button>
    </section>
    <div className="tip-banner"><span><Sparkles size={20} /></span><p><strong>{tr('Study tip', 'Conseil d’étude', 'نصيحة للدراسة')}</strong> · {tr(`Just ${profile.study_minutes || 30} focused minutes a day can change everything. You've got this.`, `Juste ${profile.study_minutes || 30} minutes concentrées par jour peuvent tout changer. Vous y arriverez.`, `٣٠ دقيقة مركزة يومياً قد تغيّر كل شيء. يمكنك ذلك.` )}</p></div>
  </div>
}

const ACCEPTED_EXTS = ['.pdf', '.docx', '.doc', '.pptx', '.ppt', '.xlsx', '.xls', '.odt', '.ods', '.odp', '.txt', '.md', '.markdown', '.csv', '.tsv', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.tif', '.tiff']
const ACCEPT_ATTR = `${ACCEPTED_EXTS.join(',')},application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`
const MAX_COURSE_FILE_BYTES = 20 * 1024 * 1024
const SUPPORTED_FORMATS_LABEL = 'PDF, Word (.docx/.doc), PowerPoint (.pptx/.ppt), Excel (.xlsx/.xls), OpenDocument Text (.odt), OpenDocument Spreadsheet (.ods), OpenDocument Presentation (.odp), Text (.txt), Markdown (.md), CSV (.csv), TSV (.tsv), Image (PNG, JPG, GIF, WebP, BMP, TIFF)'

function validateCourseFile(file) {
  if (!file) return null
  const ext = `.${file.name.split('.').pop().toLowerCase()}`
  if (!ACCEPTED_EXTS.includes(ext)) {
    return { code: 'unsupported_format', fileName: file.name, message: 'unsupported', details: { formats: SUPPORTED_FORMATS_LABEL, max_file_mb: 20, max_chars: 1000000, max_units: 500 } }
  }
  if (file.size > MAX_COURSE_FILE_BYTES) {
    return { code: 'file_too_large', fileName: file.name, message: 'too large', details: { max_file_mb: 20, formats: SUPPORTED_FORMATS_LABEL, max_chars: 1000000, max_units: 500 } }
  }
  return null
}

function CourseList({ courses, open, onUpload, busy, autofocus, lang = 'en' }) {
  const tr3 = (en, fr, ar) => (lang === 'fr' ? fr : lang === 'ar' ? ar : en)
  const [file, setFile] = useState(null)
  const [text, setText] = useState('')
  const [title, setTitle] = useState('')
  const [mode, setMode] = useState('pdf')
  const [showUpload, setShowUpload] = useState(false)
  const [analysisLang, setAnalysisLang] = useState('auto')
  const [libraryQuery, setLibraryQuery] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [uploadError, setUploadError] = useState(null)
  const [driveUrl, setDriveUrl] = useState('')
  useEffect(() => { if (autofocus) setShowUpload(true) }, [autofocus])
  useEffect(() => { if (showUpload && autofocus) document.getElementById('course-title')?.focus() }, [showUpload, autofocus])
  const pickFile = (picked) => {
    if (submitting) return
    setFile(picked || null)
    setUploadError(picked ? validateCourseFile(picked) : null)
  }
  const removeFile = () => {
    setFile(null); setUploadError(null)
    const input = document.getElementById('course-file')
    if (input) input.value = ''
  }
  const uploadErrorFrom = (error, fileName) => ({
    code: error?.code || '', kind: error?.kind || '', retryAfter: error?.retryAfter,
    message: error?.message || '', fileName: fileName || '',
  })
  const doSubmit = async () => {
    if (submitting) return
    setSubmitting(true)
    try {
      if (mode === 'pdf') {
        if (!file || uploadError) return
        const body = new FormData()
        body.append('file', file)
        body.append('title', title.trim() || file.name.replace(/\.[^.]+$/, ''))
        body.append('language', analysisLang)
        const data = await onUpload(body, (error) => setUploadError(uploadErrorFrom(error, file.name)))
        if (data) { removeFile(); setTitle(''); setUploadError(null) }
        return
      }
      const data = await onUpload({ title: title.trim() || 'My course', course_text: text, language: analysisLang })
      if (data) { setText(''); setTitle('') }
    } finally {
      setSubmitting(false)
    }
  }
  const submit = (event) => { event.preventDefault(); doSubmit() }
  const importGoogle = async () => {
    if (!driveUrl.trim() || submitting) return
    setSubmitting(true)
    try {
      const data = await onUpload(
        { drive_url: driveUrl.trim(), title: title.trim(), language: analysisLang },
        (error) => setUploadError(uploadErrorFrom(error, '')))
      if (data) { setDriveUrl(''); setUploadError(null) }
    } finally {
      setSubmitting(false)
    }
  }
  return <>
    <div className="page-heading"><div><span className="eyebrow">{tr3('YOUR KNOWLEDGE LIBRARY', 'VOTRE BIBLIOTHÈQUE', 'مكتبة معرفتك')}</span><h1>{tr3('My courses', 'Mes cours', 'دوراتي')}</h1>
      <p>{tr3('Turn course material into meaningful understanding.', 'Transformez vos supports en compréhension durable.', 'حوّل مواد المقرر إلى فهم عميق.')}</p></div>
      <button className="button primary" type="button" aria-expanded={showUpload} onClick={() => setShowUpload((v) => !v)}><Plus size={17} /> {tr3('Add course', 'Ajouter un cours', 'إضافة مقرر')}</button></div>
    {showUpload && <section className="surface upload-panel"><div className="upload-head"><span className="upload-icon"><UploadCloud size={24} /></span>
      <div><h2>{tr3('Add something new', 'Ajouter un élément', 'أضف شيئاً جديداً')}</h2><p>{tr3('Upload your notes or paste course text. StudyPilot will do the heavy lifting.', 'Importez vos notes ou collez le texte du cours. StudyPilot s’occupe du reste.', 'ارفع ملاحظاتك أو الصق نص المقرر. سيتولى StudyPilot الباقي.')}</p></div>
      <button className="icon-button upload-close" type="button" aria-label={tr3('Close upload form', 'Fermer le formulaire', 'إغلاق النموذج')} onClick={() => setShowUpload(false)}><X size={19} /></button></div>
      {uploadError && <div className="upload-error" role="alert" id="course-upload-error"><span>{localizedError(uploadError, lang, file?.name || uploadError.fileName || '')}</span>
        {file && !validateCourseFile(file) && <button className="button outline small" type="button" onClick={doSubmit}>{tr3('Try again', 'Réessayer', 'حاول مجدداً')}</button>}
        {file && <button className="button outline small" type="button" onClick={removeFile}>{tr3('Remove file', 'Retirer le fichier', 'إزالة الملف')}</button>}</div>}
      <div className="segmented" aria-label={tr3('Course input type', 'Type d’entrée du cours', 'نوع إدخال المقرر')}><button type="button" disabled={submitting} className={mode === 'pdf' ? 'selected' : ''} onClick={() => setMode('pdf')}>{tr3('Upload a file', 'Importer un fichier', 'رفع ملف')}</button>
        <button type="button" disabled={submitting} className={mode === 'text' ? 'selected' : ''} onClick={() => setMode('text')}>{tr3('Paste text', 'Coller du texte', 'لصق نص')}</button></div>
      <form className="upload-form" onSubmit={submit}>
        <label htmlFor="course-title">{tr3('Course title', 'Titre du cours', 'عنوان المقرر')}</label>
        <input id="course-title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={180}
          placeholder={tr3('e.g. Introduction to Biology', 'ex. Introduction à la biologie', 'مثال: مقدمة في علم الأحياء')} />
        <label htmlFor="analysis-language">{tr3('Analysis language', 'Langue d’analyse', 'لغة التحليل')}</label>
        <select id="analysis-language" value={analysisLang} onChange={(e) => setAnalysisLang(e.target.value)}>
          <option value="auto">{tr3('Source language (auto)', 'Langue source (auto)', 'لغة المصدر (تلقائي)')}</option><option value="en">English</option><option value="fr">Français</option><option value="ar">العربية</option>
        </select>
        {mode === 'pdf' ? <><div className={`file-drop${uploadError ? ' has-error' : ''}`}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => { e.preventDefault(); pickFile(e.dataTransfer.files?.[0] || null) }}>
          <UploadCloud size={30} /><label htmlFor="course-file">
          <strong>{file ? file.name : tr3('Choose a file', 'Choisir un fichier', 'اختر ملفاً')}</strong><span>{tr3('PDF, Word, PowerPoint, Excel, OpenDocument, text, Markdown, CSV or image — up to 20 MB. Long courses are analyzed in the background.', 'PDF, Word, PowerPoint, Excel, OpenDocument, texte, Markdown, CSV ou image — jusqu’à 20 Mo. Les longs cours sont analysés en arrière-plan.', 'PDF أو Word أو PowerPoint أو Excel أو OpenDocument أو نص أو Markdown أو CSV أو صورة — حتى 20 MB. يتم تحليل المقررات الطويلة في الخلفية.')}</span></label>
          <input id="course-file" className="file-input-hidden" type="file" accept={ACCEPT_ATTR}
            aria-invalid={!!uploadError} aria-describedby={uploadError ? 'course-upload-error' : undefined}
            onChange={(e) => pickFile(e.target.files?.[0] || null)} /></div>
          <div className="upload-steps" aria-hidden="true">
            <span><Sparkles size={16} /> {tr3('AI analysis', 'Analyse IA', 'تحليل الذكاء الاصطناعي')}</span>
            <span><BookOpen size={16} /> {tr3('OCR for scanned pages', 'OCR pour pages scannées', 'OCR للصفحات الممسوحة')}</span>
            <span><FileQuestion size={16} /> {tr3('Notes & quiz generation', 'Génération de notes et quiz', 'إنشاء الملاحظات والاختبار')}</span>
          </div></>
          : <><label htmlFor="course-text">{tr3('Course content', 'Contenu du cours', 'محتوى المقرر')}</label><textarea id="course-text" rows={6} required
            aria-describedby="course-text-limit" value={text} onChange={(e) => setText(e.target.value)}
            placeholder={tr3('Paste your course notes or lecture content here...', 'Collez vos notes de cours ici...', 'الصق ملاحظات مقررك هنا...')} />
            <small id="course-text-limit" className={text.length > 1000000 ? 'text-warning' : 'muted'}>
              {text.length.toLocaleString()} {tr3('characters. Long courses are prepared in full — nothing is cut off.', 'caractères. Les longs cours sont préparés en entier — rien n’est tronqué.', 'حرفاً. يتم تجهيز المقررات الطويلة كاملة — لا يُحذف شيء.')}
            </small></>}
        {submitting && <div className="upload-loading" role="status" aria-live="polite">
          <AiDots />
          <div><strong>{uiText(lang).analysisReading}</strong><p>{uiText(lang).analysisWaiting}</p></div>
          <div className="upload-loading-bar" aria-hidden="true"><span /></div>
        </div>}
        <button className="button primary" disabled={submitting || (mode === 'text' && text.length > 1000000) || (mode === 'pdf' && !!uploadError)} type="submit">
          {submitting ? <><AiDots /> {tr3('Analysing…', 'Analyse en cours…', 'جارٍ التحليل…')}</> : <>{tr3('Analyze course', 'Analyser le cours', 'حلّل المقرر')} <Sparkles size={17} /></>}</button>
      </form>
      <div className="upload-google">
        <label htmlFor="drive-url">{tr3('Import from Google Drive (Docs, Sheets, Slides)', 'Importer depuis Google Drive (Docs, Sheets, Slides)', 'استيراد من Google Drive ‏(Docs وSheets وSlides)')}</label>
        <div className="action-row">
          <input id="drive-url" type="url" value={driveUrl} onChange={(e) => setDriveUrl(e.target.value)}
            placeholder={tr3('Paste a Google Drive / Docs / Sheets / Slides link', 'Collez un lien Google Drive / Docs / Sheets / Slides', 'الصق رابط Google Drive / Docs / Sheets / Slides')} />
          <button className="button outline" type="button" disabled={!driveUrl.trim()} onClick={importGoogle}>{tr3('Import', 'Importer', 'استيراد')}</button>
        </div>
      </div>
    </section>}
    <div className="section-heading"><div><span className="eyebrow">{tr3('READY WHEN YOU ARE', 'PRÊT QUAND VOUS L’ÊTES', 'جاهز عندما تكون')}</span><h2>{tr3('Your library', 'Votre bibliothèque', 'مكتبتك')} <span className="count-pill">{courses.length}</span></h2></div></div>
    {courses.length > 1 && <div className="search-box library-filter" role="search">
      <Search size={20} />
      <label htmlFor="library-filter" className="sr-only">{tr3('Filter your courses', 'Filtrer vos cours', 'تصفية مقرراتك')}</label>
      <input id="library-filter" type="search" value={libraryQuery} onChange={(e) => setLibraryQuery(e.target.value)}
        placeholder={tr3('Filter by title...', 'Filtrer par titre...', 'تصفية حسب العنوان...')} />
    </div>}
    {courses.length ? <><div className="course-grid">{courses.filter((course) => !libraryQuery.trim() || course.title.toLocaleLowerCase().includes(libraryQuery.trim().toLocaleLowerCase())).map((course) =>
      <button key={course.id} className="library-card" onClick={() => open(course.id)}>
        <span className="library-icon"><FileText size={25} /></span>
        <span className="library-body"><strong>{course.title}</strong><small>{
          course.status && course.status !== 'ready'
            ? course.status === 'failed'
              ? uiText(document.documentElement.lang || 'en').needsAttention
              : `${uiText(document.documentElement.lang || 'en').preparingCourse} · ${Math.round((course.progress || 0) / Math.max(course.total || 1, 1) * 100)}%`
            : `${course.analysis?.summary?.slice(0, 150) || tr3('Explore your course', 'Explorez votre cours', 'استكشف مقررك')}...`
        }</small>
          <span className="library-meta">{course.quizzes.length} {course.quizzes.length === 1 ? tr3('quiz', 'quiz', 'اختبار') : tr3('quizzes', 'quiz', 'اختبارات')} · {new Date(course.created_at).toLocaleDateString()}</span></span>
        <span className="library-arrow"><ArrowRight size={18} /></span></button>)}</div>
      {libraryQuery.trim() && courses.filter((course) => course.title.toLocaleLowerCase().includes(libraryQuery.trim().toLocaleLowerCase())).length === 0 && <p className="muted top-gap">{tr3('No course matches this filter.', 'Aucun cours ne correspond à ce filtre.', 'لا يوجد مقرر يطابق هذا المرشح.')}</p>}</>
      : <div className="empty-state"><BookOpen size={35} /><h3>{tr3('A blank page is a beginning.', 'Une page blanche est un début.', 'الصفحة الفارغة بداية جديدة.')}</h3><p>{tr3('Add your first course to see it here.', 'Ajoutez votre premier cours pour le voir ici.', 'أضف مقررك الأول لتراه هنا.')}</p>
        <button className="button primary top-gap" type="button" onClick={() => setShowUpload(true)}><Plus size={16} /> {tr3('Add your first course', 'Ajouter votre premier cours', 'أضف مقررك الأول')}</button></div>}
  </>
}

function QuizPanel({ course, run, busy, refresh, notify, user, initialGenerated = null, onOpenMistakes }) {
  const [generated, setGenerated] = useState(initialGenerated)
  const [quizId, setQuizId] = useState(initialGenerated?.quiz_id || initialGenerated?.id || null)
  const [answers, setAnswers] = useState({})
  const [result, setResult] = useState(null)
  const [mistakes, setMistakes] = useState({})
  const stored = course.quizzes.find((quiz) => quiz.id === quizId) || course.quizzes.at(-1)
  const active = generated || stored
  const questions = result?.questions || active?.questions || []
  // Mistake Detective always opens on the ORIGINAL attempt: for a linked
  // corrective result that is corrective_for.attempt_id, not this attempt.
  const detectiveAttemptId = result?.corrective_for?.attempt_id || result?.attempt_id
  const answeredCount = questions.filter((_, i) => answers[i] !== undefined).length
  const [quizMode, setQuizMode] = useState('smart')
  const [countPreset, setCountPreset] = useState('10')
  const [customCount, setCustomCount] = useState('10')
  const [difficulty, setDifficulty] = useState('mixed')
  const [coverage, setCoverage] = useState('entire_course')
  const [selectedConcepts, setSelectedConcepts] = useState([])
  const [jobProgress, setJobProgress] = useState(null)
  const quizChoiceRef = useRef(null)
  const [offlineSaved, setOfflineSaved] = useState(false)
  const [resumableJob, setResumableJob] = useState(null)
  const conceptTitles = [...new Set([
    ...(course.analysis?.concepts || []).map((c) => c.title).filter(Boolean),
    ...(course.concepts || []).map((c) => (typeof c === 'string' ? c : c.title)).filter(Boolean),
  ])]
  const s = uiText(user?.language || 'en')
  const tr3 = (en, fr, ar) => (user?.language === 'fr' ? fr : user?.language === 'ar' ? ar : en)
  useEffect(() => {
    if (initialGenerated) {
      setGenerated(initialGenerated)
      setQuizId(initialGenerated.quiz_id || initialGenerated.id || null)
      setResult(null); setAnswers({}); setMistakes({})
    }
  }, [initialGenerated])
  const requestedCount = countPreset === 'custom'
    ? Math.min(50, Math.max(1, Number.parseInt(customCount, 10) || 0))
    : Number.parseInt(countPreset, 10)
  const applyGenerated = async (data) => {
    if (data) { setGenerated(data); setQuizId(data.quiz_id); setResult(null); setAnswers({}); setMistakes({}); await refresh() }
  }
  const finalizeQuizJob = async (jobId) => {
    try {
      const fin = await api(`/quiz/generate/${jobId}/finalize/`, { method: 'POST', body: {} })
      setJobProgress(null); setResumableJob(null)
      return fin
    } catch { return null }
  }
  const quizMountedRef = useRef(true)
  useEffect(() => {
    quizMountedRef.current = true
    return () => { quizMountedRef.current = false }
  }, [])
  const pollJob = async (jobId, total, isSmart = false, createdAt = null) => {
    // 60-second initial-wait rule: Smart finalizes automatically with the
    // validated questions available; Manual asks the student to start
    // with what is ready or keep waiting (generation resumes from saved
    // questions, never regenerating them).
    // The deadline anchors to the JOB's creation time, not to when this
    // component mounted: navigating away and back must not restart the
    // 60s wait or hide the ready choice (observed live defect).
    const parsedStart = createdAt ? Date.parse(createdAt) : NaN
    const startedAt = Number.isFinite(parsedStart) ? parsedStart : Date.now()
    let waitingChosen = false
    const deadlinePassed = () => Date.now() - startedAt >= 60000
    for (let attempt = 0; attempt < 900; attempt += 1) {
      if (!quizMountedRef.current) return null
      await new Promise((resolve) => setTimeout(resolve, 2000))
      let status
      try { status = await api(`/quiz/generate/${jobId}/status/`) } catch { continue }
      const generated = status.generated_count || 0
      const totalCount = status.requested_count || total
      const smart = isSmart || !!status.smart
      setJobProgress({
        jobId, generated, total: totalCount, isSmart: smart,
        status: status.status, error: status.error || null,
        nextAttemptIn: status.next_attempt_in || 0, cancellable: !!status.cancellable,
      })
      if (status.status === 'ready') { setJobProgress(null); setResumableJob(null); return status }
      if (status.status === 'failed' || status.status === 'cancelled') {
        setJobProgress(null)
        if (status.resumable) setResumableJob({ id: jobId, generated, total: totalCount, smart })
        if (status.status === 'failed') notify(s.quizFailed)
        return null
      }
      if (smart && deadlinePassed() && generated >= 1) {
        const fin = await finalizeQuizJob(jobId)
        if (fin) return fin
        // Finalize failed transiently: keep polling and retry next tick.
      }
      const needsChoice = deadlinePassed() && generated < totalCount && !waitingChosen
        && (!smart || generated === 0)
      if (needsChoice) {
        quizChoiceRef.current = null
        setJobProgress((prev) => (prev ? { ...prev, showChoice: true } : prev))
        let decided = null
        while (decided === null) {
          if (!quizMountedRef.current) return null
          await new Promise((resolve) => setTimeout(resolve, 2000))
          if (quizChoiceRef.current) { decided = quizChoiceRef.current; break }
          try {
            const again = await api(`/quiz/generate/${jobId}/status/`)
            if (again.status === 'ready') { setJobProgress(null); setResumableJob(null); return again }
            if (again.status === 'failed' || again.status === 'cancelled') {
              setJobProgress(null)
              if (again.resumable) setResumableJob({ id: jobId, generated: again.generated_count || 0, total: again.requested_count || totalCount, smart: !!again.smart || smart })
              if (again.status === 'failed') notify(s.quizFailed)
              return null
            }
            setJobProgress({
              jobId, generated: again.generated_count || 0, total: again.requested_count || totalCount,
              isSmart: smart, status: again.status, error: again.error || null,
              nextAttemptIn: again.next_attempt_in || 0, cancellable: !!again.cancellable, showChoice: true,
            })
          } catch {}
        }
        setJobProgress((prev) => (prev ? { ...prev, showChoice: false } : prev))
        if (decided === 'start') {
          const fin = await finalizeQuizJob(jobId)
          if (fin) return fin
        }
        waitingChosen = true
      }
    }
    setJobProgress(null); notify(tr3('Quiz generation is taking longer than expected — check back shortly.', 'La génération du quiz prend plus de temps que prévu — revenez dans un moment.', 'يستغرق إنشاء الاختبار وقتاً أطول من المتوقع — تحقق بعد قليل.'))
    return null
  }
  const cancelJob = async () => {
    if (!jobProgress?.jobId) return
    try { await api(`/quiz/generate/${jobProgress.jobId}/cancel/`, { method: 'POST', body: {} }) } catch {}
  }
  // Silent background sync while the resumable banner is showing: the
  // worker keeps generating server-side after a failure/resume, and the
  // student must see saved questions appear without navigating away and
  // back (observed live defect). Bounded (~30 min), stops on terminal
  // states, and applying a ready quiz cancels the banner exactly once.
  const resumableId = resumableJob?.id || null
  useEffect(() => {
    if (!resumableId || jobProgress) return undefined
    let cancelled = false
    let polls = 0
    const tick = async () => {
      polls += 1
      if (cancelled || polls > 225) return
      try {
        const st = await api(`/quiz/generate/${resumableId}/status/`)
        if (cancelled) return
        if (st.status === 'ready' && (st.quiz_id || st.questions)) {
          setResumableJob(null)
          await applyGenerated(st)
          return
        }
        if (st.status === 'failed' || st.status === 'cancelled') {
          setResumableJob((prev) => (prev ? {
            ...prev, generated: st.generated_count || prev.generated, total: st.requested_count || prev.total,
          } : prev))
          return
        }
        setResumableJob((prev) => (prev ? {
          ...prev, generated: st.generated_count || 0, total: st.requested_count || prev.total,
        } : prev))
      } catch {}
      if (!cancelled) timer = setTimeout(tick, 8000)
    }
    let timer = setTimeout(tick, 8000)
    return () => { cancelled = true; clearTimeout(timer) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resumableId, !!jobProgress])
  const resumeJob = async () => {
    if (!resumableJob?.id) return
    const resumed = await run(`/quiz/generate/${resumableJob.id}/resume/`, {})
    if (resumed?.job_id) {
      setResumableJob(null)
      setJobProgress({ jobId: resumed.job_id, generated: resumed.generated_count || 0, total: resumed.requested_count || resumableJob.total, status: resumed.status, cancellable: true, isSmart: !!resumableJob.smart })
      const ready = await pollJob(resumed.job_id, resumed.requested_count || resumableJob.total, !!resumableJob.smart, resumed.created_at)
      if (ready) await applyGenerated(ready)
    }
  }
  const generatingRef = useRef(false)
  const generate = async () => {
    // Single-flight guard: auto-generate on mount + a manual click (or a
    // StrictMode remount) must never start two generations/pollers for
    // the same mount — that produced duplicate finalize calls.
    if (generatingRef.current) return
    if (quizMode === 'custom' && countPreset === 'custom' && (!Number.parseInt(customCount, 10) || requestedCount < 1)) { notify(s.chooseCount); return }
    if (quizMode === 'custom' && coverage === 'concepts' && !selectedConcepts.length) { notify(s.chooseConcept); return }
    generatingRef.current = true
    try {
      const data = await run('/quiz/generate/', quizMode === 'smart'
        ? { course_id: course.id, smart: true }
        : {
            course_id: course.id, question_count: requestedCount, difficulty, coverage,
            ...(coverage === 'concepts' ? { concepts: selectedConcepts } : {}),
          })
      if (data?.job_id) {
        setResumableJob(null)
        setJobProgress({ jobId: data.job_id, generated: data.generated_count || 0, total: data.requested_count || requestedCount, status: data.status || 'queued', cancellable: true, isSmart: quizMode === 'smart' })
        const ready = await pollJob(data.job_id, requestedCount, quizMode === 'smart', data.created_at)
        if (ready) await applyGenerated(ready)
        return
      }
      await applyGenerated(data)
    } finally {
      generatingRef.current = false
    }
  }
  const generateCorrective = async (question, index) => {
    // Link the practice quiz to the exact original mistake so its result
    // updates that mistake's status instead of replacing the attempt.
    const data = await run('/quiz/corrective/', { course_id: course.id, question_count: 4, difficulty: 'mixed', coverage: 'weak_points', attempt_id: result?.attempt_id, question_index: index, mistake_case_id: mistakes[index]?.mistake_case_id || undefined, details: `Corrective practice: create questions that address the same concept as this missed question, without repeating it verbatim. Missed question: ${question.question} Correct answer: ${question.options?.[question.correct_index] || ''}` })
    if (data) { await applyGenerated(data) }
  }
  const autoGenerateTried = useRef(false)
  const [mountRefreshed, setMountRefreshed] = useState(false)
  useEffect(() => {
    // Refresh first: courses state may be stale (a quiz finalized while
    // the student was on another tab). Auto-generating against stale
    // state fired a duplicate generation for an already-ready quiz.
    refresh().catch(() => {}).finally(() => setMountRefreshed(true))
  }, [])
  useEffect(() => {
    // Guard against StrictMode double-invocation in dev firing two
    // generations (duplicate quota consumption) for the same mount.
    if (mountRefreshed && !generated && !stored && !autoGenerateTried.current) {
      autoGenerateTried.current = true
      generate()
    }
  }, [generated, stored, mountRefreshed])
  const submit = async (event) => {
    event.preventDefault()
    const ordered = questions.map((_, index) => answers[index])
    if (!navigator.onLine) {
      const accountKey = `studypilot.offline.${user?.username || 'anon'}`
      const clientAttemptId = crypto?.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`
      let payloadHash = ''
      try {
        const msg = new TextEncoder().encode(JSON.stringify({answers: ordered, quiz_id: active.quiz_id || active.id}))
        const buf = await crypto.subtle.digest('SHA-256', msg)
        payloadHash = Array.from(new Uint8Array(buf)).map(b=>b.toString(16).padStart(2,'0')).join('')
      } catch {}
      try {
        await queueAttempt(accountKey, { client_attempt_id: clientAttemptId, quiz_id: active.quiz_id || active.id, answers: ordered, payload_hash: payloadHash })
        setOfflineSaved(true)
      } catch (e) {
        notify(e.message || 'Offline pack is locked. Unlock it before saving attempts offline.')
      }
      return
    }
    const data = await run('/quiz/submit/', { quiz_id: active.quiz_id || active.id, answers: ordered })
    if (data) { setResult(data); await refresh() }
  }
  return <div className="quiz-layout">
    <section className="surface inner-card">
    <div className="card-heading"><div><span className="eyebrow">{tr3('PRACTICE MAKES PROGRESS', 'LA PRATIQUE FAIT PROGRESSER', 'التدريب يصنع التقدم')}</span><h3>{tr3('Test your knowledge', 'Testez vos connaissances', 'اختبر معرفتك')}</h3></div><FileQuestion size={23} className="accent-icon" /></div>
    <p className="muted">{tr3('Questions are generated from this course, never from thin air.', 'Les questions sont générées à partir de ce cours, jamais inventées.', 'تُنشأ الأسئلة من هذا المقرر، لا من فراغ.')}</p>
    <div className="segmented top-gap" aria-label={s.quizCount}>
      <button type="button" className={quizMode === 'smart' ? 'selected' : ''} onClick={() => setQuizMode('smart')}>{s.smartMode}</button>
      <button type="button" className={quizMode === 'custom' ? 'selected' : ''} onClick={() => setQuizMode('custom')}>{s.customMode}</button>
    </div>
    {quizMode === 'smart'
      ? <p className="muted">{s.smartDescription}</p>
      : <>
    <div className="field"><label htmlFor="quiz-count">{s.quizCount}</label>
      <select id="quiz-count" value={countPreset} onChange={(e) => setCountPreset(e.target.value)}>
        {[5, 10, 20, 30, 50].map((n) => <option key={n} value={n}>{n} {tr3('questions', 'questions', 'أسئلة')}</option>)}
        <option value="custom">{tr3('Custom number…', 'Nombre personnalisé…', 'عدد مخصص…')}</option>
      </select></div>
    {countPreset === 'custom' && <div className="field"><label htmlFor="quiz-custom-count">{s.quizCount} (1–50)</label>
      <input id="quiz-custom-count" type="number" min="1" max="50" value={customCount} onChange={(e) => setCustomCount(e.target.value)} /></div>}
    <div className="field"><label htmlFor="quiz-difficulty">{s.difficulty}</label>
      <select id="quiz-difficulty" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
        <option value="easy">{s.easy}</option><option value="medium">{s.medium}</option>
        <option value="hard">{s.hard}</option><option value="mixed">{s.mixed}</option>
      </select></div>
    <div className="field"><label htmlFor="quiz-coverage">{s.coverage}</label>
      <select id="quiz-coverage" value={coverage} onChange={(e) => setCoverage(e.target.value)}>
        <option value="entire_course">{s.entireCourse}</option>
        <option value="concepts">{s.specificConcepts}</option>
        <option value="weak_points">{s.weakPoints}</option>
      </select></div>
    {coverage === 'concepts' && <div className="field"><span>{tr3('Concepts to cover', 'Concepts à couvrir', 'مفاهيم لتغطيتها')}</span>
      {conceptTitles.length ? conceptTitles.map((title) => (
        <label key={title} className="option"><input type="checkbox" checked={selectedConcepts.includes(title)}
          onChange={(e) => setSelectedConcepts((old) => e.target.checked ? [...old, title] : old.filter((t) => t !== title))} />
          <span className="option-text">{title}</span></label>
      )) : <p className="muted">{tr3('No concepts are available yet — generate Knowledge DNA first, or choose another coverage.', 'Aucun concept disponible — générez d’abord l’ADN des connaissances ou choisissez une autre couverture.', 'لا مفاهيم متاحة بعد — أنشئ خريطة المعرفة أولاً أو اختر تغطية أخرى.')}</p>}</div>}
      </>}
    {jobProgress && <div className="field" aria-live="polite">
      <span>{s.quizPreparing} <AiDots /></span>
      {jobProgress.isSmart ? <>
        {jobProgress.nextAttemptIn > 0 && <span>{(s.quizQuotaWait || '').replace('{seconds}', jobProgress.nextAttemptIn)}</span>}
        {jobProgress.showChoice && jobProgress.generated === 0 && <span>{s.quizNoQuestionsYet}</span>}
      </> : <>
        <span>{jobProgress.generated} of {jobProgress.total} ready. {s.quizWaiting}</span>
        {jobProgress.nextAttemptIn > 0 && <span>{(s.quizQuotaWait || '').replace('{seconds}', jobProgress.nextAttemptIn)}</span>}
        <span className="rail-bar quiz-progress-bar" role="progressbar" aria-label={s.quizGenerationProgress} aria-valuemin={0} aria-valuemax={jobProgress.total} aria-valuenow={jobProgress.generated}>
          <span style={{ width: `${jobProgress.total ? Math.round((jobProgress.generated / jobProgress.total) * 100) : 0}%` }} /></span>
        {jobProgress.showChoice && jobProgress.generated === 0 && <span>{s.quizNoQuestionsYet}</span>}
      </>}
      {jobProgress.showChoice && <span className="quiz-choice">
        {jobProgress.generated > 0 && <button className="button primary small" type="button" onClick={() => { quizChoiceRef.current = 'start' }}>{(s.quizStartWith || '').replace('{count}', jobProgress.generated)}</button>}
        <button className="button outline small" type="button" onClick={() => { quizChoiceRef.current = 'wait' }}>{s.quizKeepWaiting}</button>
      </span>}
      {jobProgress.cancellable && <button type="button" className="button outline small" onClick={cancelJob}>{s.cancelGeneration}</button>}
    </div>}
    {resumableJob && !jobProgress && <div className="field">
      <span>{s.resumeSaved}{resumableJob.smart ? '' : ` (${resumableJob.generated} of ${resumableJob.total})`}</span>
      {resumableJob.generated > 0 && <button type="button" className="button outline small" disabled={busy} onClick={async () => { const fin = await finalizeQuizJob(resumableJob.id); if (fin) await applyGenerated(fin) }}>{(s.quizStartWith || '').replace('{count}', resumableJob.generated)}</button>}
      <button type="button" className="button primary small" onClick={resumeJob} disabled={busy}>{s.resumeGeneration}</button>
    </div>}
    <button className="button outline" type="button" onClick={generate} disabled={busy || !!jobProgress}><Plus size={17} /> {s.generateQuiz}</button>
    {offlineSaved && <p className="muted top-gap" role="status">{tr3('Saved on this device. It will sync when you reconnect.', 'Enregistré sur cet appareil. Synchronisation à la reconnexion.', 'محفوظ على هذا الجهاز. سيتم مزامنته عند إعادة الاتصال.')}</p>}
    {course.quizzes.length > 1 && <div className="field top-gap"><label htmlFor="quiz-select">{tr3('Previous quizzes', 'Quiz précédents', 'اختبارات سابقة')}</label>
      <select id="quiz-select" value={quizId || stored?.id || ''} onChange={(e) => {
        setQuizId(e.target.value); setGenerated(null); setResult(null); setAnswers({})
      }}>{course.quizzes.map((quiz, index) => <option key={quiz.id} value={quiz.id}>Quiz {index + 1} · {new Date(quiz.created_at).toLocaleDateString()}</option>)}</select></div>}
    {questions.length ? <form onSubmit={submit} className="question-list">
      <div className="quiz-progress-head">
        <span>{active?.smart ? `${s.smartQuizLabel} · ` : ''}{s.quizAnswered.replace('{done}', result ? questions.length : answeredCount).replace('{total}', questions.length)}</span>
        <span className="rail-bar quiz-progress-bar" role="progressbar" aria-label={s.quizProgress} aria-valuemin={0} aria-valuemax={questions.length} aria-valuenow={result ? questions.length : answeredCount}><span style={{ width: `${questions.length ? Math.round(((result ? questions.length : answeredCount) / questions.length) * 100) : 0}%` }} /></span>
      </div>
      {questions.map((question, index) => <fieldset key={`${active.id || active.quiz_id}-${index}`} className="question">
        <legend><span className="question-number">{String(index + 1).padStart(2, '0')}</span>{question.question}</legend>
        <div className="options">{question.options.map((option, optionIndex) => {
          const selected = (result?.answers || answers)[index] === optionIndex
          const correct = result && question.correct_index === optionIndex
          return <label key={optionIndex} className={`option ${selected ? 'chosen' : ''} ${correct ? 'correct' : ''} ${result && selected && !correct ? 'incorrect' : ''}`}>
            <input type="radio" name={`question-${index}`} checked={selected} disabled={!!result}
              onChange={() => setAnswers((old) => ({ ...old, [index]: optionIndex }))} required />
            <span className="option-letter">{String.fromCharCode(65 + optionIndex)}</span><span className="option-text">{option}</span>
            {correct && <Check size={18} />}</label>
        })}</div>
        {result && <><p className={`answer-explanation ${result.answers?.[index] === question.correct_index ? 'exp-ok' : 'exp-bad'}`}><strong>{tr3('Why:', 'Pourquoi :', 'لماذا:')}</strong> {question.explanation}</p><SourceReferences sourceQuote={question.source_quote} courseTitle={course.title} lang={user?.language || 'en'} /></>}
        {result && result.answers?.[index] !== question.correct_index && <div className="top-gap">
          <div className="action-row">
          <button type="button" className="button outline small" onClick={async () => {
            const data = await run('/mistake-diagnosis/', { course_id: course.id, attempt_id: result.attempt_id, question_index: index, language: user?.language || 'en', details: `Question: ${question.question}\nSelected: ${question.options[result.answers[index]] || ''}\nCorrect: ${question.options[question.correct_index] || ''}` })
            if (data) setMistakes((m) => ({ ...m, [index]: data }))
          }}>{tr3('Understand my mistake', 'Comprendre mon erreur', 'افهم خطئي')}</button>
          <button type="button" className="button primary small" disabled={busy} onClick={() => generateCorrective(question, index)}><Target size={15} /> {tr3('Corrective practice', 'Exercice correctif', 'تدريب تصحيحي')}</button>
          {onOpenMistakes && <button type="button" className="button outline small" onClick={() => onOpenMistakes(course.id, detectiveAttemptId)}><FileQuestion size={15} /> {tr3('Open in Mistake Detective', "Ouvrir dans le Détective d'erreurs", 'افتح في محقق الأخطاء')}</button>}
          </div>
          {mistakes[index] && <div className="answer-explanation top-gap"><strong>{tr3('Possible misconception (hypothesis):', 'Idée reçue possible (hypothèse) :', 'تصور خاطئ محتمل (فرضية):')}</strong> {mistakes[index].misconceptions?.[0]?.detail || mistakes[index].mistake?.[0]?.explanation || tr3('Review the course source.', 'Revoir la source du cours.', 'راجع مصدر المقرر.')}
            {mistakes[index].misconceptions?.[0]?.source_quote && <small> Source: “{mistakes[index].misconceptions[0].source_quote}”</small>}
          </div>}
        </div>}
      </fieldset>)}
      {result ? <div className="score-panel"><span className="score-ring" role="img" aria-label={`${result.total ? Math.round((result.correct / result.total) * 100) : 0}%`}>
        <svg viewBox="0 0 64 64" width="64" height="64"><circle cx="32" cy="32" r="26" fill="none" stroke="#dbe7f5" strokeWidth="6" />
        <circle cx="32" cy="32" r="26" fill="none" stroke="#22c55e" strokeWidth="6" strokeLinecap="round"
          strokeDasharray={2 * Math.PI * 26} strokeDashoffset={2 * Math.PI * 26 * (1 - (result.total ? result.correct / result.total : 0))}
          transform="rotate(-90 32 32)" /></svg>
        <strong>{result.total ? Math.round((result.correct / result.total) * 100) : 0}%</strong></span><span><strong>{result.correct} / {result.total} {tr3('correct', 'correctes', 'صحيحة')}</strong>
        <small>{result.already_submitted ? tr3('Your saved first attempt', 'Votre première tentative enregistrée', 'محاولتك الأولى المحفوظة') : tr3('Keep learning, keep growing.', 'Continuez à apprendre et à progresser.', 'واصل التعلم والتقدم.')}{result.mistake_status === 'corrected' ? tr3(' The original mistake is now corrected.', ' L’erreur d’origine est maintenant corrigée.', ' تم تصحيح الخطأ الأصلي الآن.') : result.mistake_status === 'in_progress' ? tr3(' The original mistake is still in progress — practice it again when you are ready.', ' L’erreur d’origine est encore en cours — retravaillez-la quand vous serez prêt.', ' ما زال الخطأ الأصلي قيد التدريب — تدرّب عليه مجددًا عندما تكون مستعدًا.') : ''}</small></span></div>
        : <button className="button primary" type="submit" disabled={questions.some((_, index) => answers[index] === undefined)}>{tr3('Submit answers', 'Envoyer mes réponses', 'أرسل الإجابات')} <ArrowRight size={16} /></button>}
    </form> : <div className="empty-small"><FileQuestion size={27} /><p>{tr3('Generate a quiz when you feel ready to practice.', 'Générez un quiz quand vous êtes prêt à pratiquer.', 'أنشئ اختباراً عندما تكون مستعداً للتدريب.')}</p></div>}
    </section>
    <aside className="surface inner-card quiz-rail">
      <h3>{tr3('Quiz Progress', 'Progression du quiz', 'تقدم الاختبار')}</h3>
      <p className="muted">{result ? tr3(`All ${questions.length} questions answered`, `Les ${questions.length} questions sont répondues`, `تمت الإجابة عن الأسئلة الـ ${questions.length} كلها`) : tr3(`${answeredCount} of ${questions.length} answered`, `${answeredCount} sur ${questions.length} répondues`, `${answeredCount} من ${questions.length} تمت الإجابة عنها`)}</p>
      <div className="rail-bar" role="progressbar" aria-label={tr3('Quiz completion', 'Achèvement du quiz', 'إكمال الاختبار')} aria-valuemin={0} aria-valuemax={questions.length || 1} aria-valuenow={result ? questions.length : answeredCount}><span style={{ width: `${questions.length ? Math.round(((result ? questions.length : answeredCount) / questions.length) * 100) : 0}%` }} /></div>
      {result ? <>
        <div className="rail-row"><span>{tr3('Correct answers', 'Réponses correctes', 'إجابات صحيحة')}</span><strong>{result.correct}</strong></div>
        <div className="rail-row"><span>{tr3('Incorrect answers', 'Réponses incorrectes', 'إجابات خاطئة')}</span><strong>{result.total - result.correct}</strong></div>
        <div className="rail-row"><span>{tr3('Score', 'Score', 'النتيجة')}</span><strong>{result.total ? Math.round((result.correct / result.total) * 100) : 0}%</strong></div>
        <p className="muted">{tr3('This result was graded by the server and recorded as learning evidence.', 'Ce résultat a été corrigé par le serveur et enregistré comme preuve d’apprentissage.', 'تم تصحيح هذه النتيجة بواسطة الخادم وتسجيلها كدليل تعلم.')}</p>
        {onOpenMistakes && result.corrective_for?.attempt_id && <button className="button primary small" type="button" onClick={() => onOpenMistakes(course.id, result.corrective_for.attempt_id)}><ArrowLeft size={16} /> {tr3('Back to original quiz', 'Retour au quiz original', 'عودة إلى الاختبار الأصلي')}</button>}
        {onOpenMistakes && !result.corrective_for?.attempt_id && result.total > result.correct && <button className="button outline small" type="button" onClick={() => onOpenMistakes(course.id, detectiveAttemptId)}><FileQuestion size={15} /> {tr3('Open in Mistake Detective', "Ouvrir dans le Détective d'erreurs", 'افتح في محقق الأخطاء')}</button>}
        <button className="button primary small" type="button" disabled={busy} onClick={generate}><Plus size={15} /> {tr3('Practice again', 'S’entraîner encore', 'تدرّب مجدداً')}</button>
      </> : <p className="muted">{tr3('Answer every question, then submit. Your score and explanations will appear here.', 'Répondez à toutes les questions, puis envoyez. Votre score et les explications apparaîtront ici.', 'أجب عن كل الأسئلة ثم أرسل. ستظهر نتيجتك والشروحات هنا.')}</p>}
    </aside>
  </div>
}

function TutorPanel({ course = null, courses = [], history = [], run, busy, refresh, notify, stats, lang = 'en', initialMode = 'tutor', mode: modeProp, onModeChange }) {
  const [question, setQuestion] = useState('')
  const [response, setResponse] = useState(null)
  const [followUps, setFollowUps] = useState(null)
  const [internalMode, setInternalMode] = useState(initialMode === 'teach_back' ? 'teach_back' : 'tutor')
  const mode = modeProp || internalMode
  const setMode = (next) => { setInternalMode(next); onModeChange?.(next) }
  const [teachBackSession, setTeachBackSession] = useState(null)
  const [verification, setVerification] = useState(null)
  const [vAnswers, setVAnswers] = useState({})
  const [vResult, setVResult] = useState(null)
  const readyCourses = courses?.length ? courses : (course ? [course] : [])
  const [teachCourseId, setTeachCourseId] = useState(course?.id || readyCourses[0]?.id || '')
  const teachCourse = course || readyCourses.find((item) => item.id === teachCourseId) || readyCourses[0] || null
  const messages = (!course
    ? (history || [])
    : (history || []).filter((message) => message.course_id === course.id
      || (message.sources || []).some((source) => source.kind === 'course' && source.course_id === course.id))
  ).slice(0, 8).reverse()
  const [streaming, setStreaming] = useState(false)
  const [attachments, setAttachments] = useState([])
  const [sending, setSending] = useState(false)
  const [live, setLive] = useState(null)
  const sendingRef = useRef(false)
  const feedRef = useRef(null)
  const s = uiText(lang)
  const tr3 = (en, fr, ar) => (lang === 'fr' ? fr : lang === 'ar' ? ar : en)
  useEffect(() => {
    if (live && mode === 'tutor' && messages.some((item) => item.question === live.question && item.answer === live.answer)) setLive(null)
  }, [messages, live])
  useEffect(() => {
    const feed = feedRef.current
    if (feed) feed.scrollTop = feed.scrollHeight
  }, [messages.length, live?.question, live?.answer])
  useEffect(() => {
    // Returning to this panel (navigation or refresh) reloads conversations
    // so server-persisted exchanges reappear without a new AI request.
    if (typeof refresh === 'function') refresh().catch(() => {})
  }, [])
  useEffect(() => {
    api('/tutor/attachments/').then((data) => setAttachments(data.items || [])).catch(() => {})
  }, [])
  const attachFile = async (picked) => {
    if (!picked) return
    const invalid = validateCourseFile(picked)
    if (invalid) { notify?.(invalid); return }
    const body = new FormData()
    body.append('file', picked)
    try {
      const created = await api('/tutor/attachments/', { method: 'POST', body })
      setAttachments((prev) => [created, ...prev])
    } catch (error) { notify?.(error) }
  }
  const removeAttachment = async (id) => {
    try {
      await api(`/tutor/attachments/${id}/`, { method: 'DELETE' })
      setAttachments((prev) => prev.filter((item) => item.id !== id))
    } catch (error) { notify?.(error) }
  }
  useEffect(() => {
    if (mode !== 'teach_back' || !teachCourse?.id) return undefined
    let active = true
    api(`/teach-back/latest/?course_id=${teachCourse.id}`)
      .then((data) => {
        if (!active || !data?.session_id) return
        setTeachBackSession(data.session_id)
        const turns = data.turns || []
        const lastAi = [...turns].reverse().find((turn) => turn.role === 'ai')
        const lastStudent = [...turns].reverse().find((turn) => turn.role === 'student')
        if (lastAi && lastStudent) {
          const restored = {
            question: lastStudent.content, answer: lastAi.content,
            feedback: data.evaluation?.feedback || '', follow_up_question: data.evaluation?.follow_up_question || '',
            session_id: data.session_id, source_quote: '', sources: [], web_sources: [], basis: '', interrupted: false,
          }
          setLive(restored)
          setResponse(restored)
        }
      })
      .catch(() => {})
    return () => { active = false }
  }, [mode, teachCourse?.id])
  const streamChat = async ({ courseId, details, historyPayload, streamMode, sessionId }) => {
    // Genuine SSE streaming. true = validated done event, false = the stream
    // started but was interrupted/failed (never fall back: that would spend a
    // second provider request), null = transport unavailable before any
    // response, so the non-streaming endpoint may be used.
    let waited = 0
    let invalidRetries = 0
    for (;;) {
    let res
    try {
      const token = decodeURIComponent(
        document.cookie.split('; ').find((c) => c.startsWith('csrftoken='))?.slice(10) || '',
      )
      res = await fetch('/api/tutor/stream/', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
        body: JSON.stringify({
          course_id: courseId || undefined, scope: 'all', mode: streamMode,
          details, history: historyPayload, language: lang,
          session_id: sessionId || undefined,
        }),
      })
    } catch { return null }
    if (!res?.ok || !res.body?.getReader) return null
    let partial = ''
    let started = false
    let restartDelay = null
    try {
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''
        for (const line of lines) {
          if (!line.startsWith('data:')) continue
          let event
          try { event = JSON.parse(line.slice(5).trim()) } catch { continue }
          if (event.type === 'delta') {
            started = true
            partial += event.text || ''
            setLive((prev) => (prev ? { ...prev, answer: partial } : prev))
          } else if (event.type === 'done') {
            started = true
            const completed = {
              question: details, answer: event.answer || partial,
              source_quote: event.source_quote || '', sources: event.sources || [],
              web_sources: event.web_sources || [], basis: event.basis || '',
              web_search: event.web_search || null,
              feedback: event.feedback || '', follow_up_question: event.follow_up_question || '',
              session_id: event.session_id || '', interrupted: false,
            }
            setLive(completed)
            setResponse(completed)
            if (streamMode === 'teach_back' && event.session_id) setTeachBackSession(event.session_id)
            await refresh()
            return true
          } else if (event.type === 'error') {
            // Daily exhaustion surfaces immediately (see task()): never
            // restart a stream against a reset hours away.
            // invalid_json (malformed provider output, 2026-12-15 prod
            // outage): retry at most twice — the backend already falls
            // through its candidate chain per attempt, so unbounded
            // restarts would multiply provider spend for one question.
            const retryable = !partial && event.code !== 'quota_exceeded' && event.kind !== 'daily'
              && (event.code === 'rate_limited' || event.code === 'quota_deferred' || event.code === 'provider_error'
                || (event.code === 'invalid_json' && invalidRetries < 2))
            if (retryable) {
              if (event.code === 'invalid_json') invalidRetries += 1
              const rawDelay = Number(event.retry_after)
              const delay = Number.isFinite(rawDelay) && rawDelay > 0 ? rawDelay : 5
              if (waited + delay <= 240) {
                restartDelay = delay
                waited += delay
                break
              }
            }
            setLive((prev) => (prev ? { ...prev, answer: partial, interrupted: true, error_code: event.code || '' } : prev))
            notify?.({ code: event.code || '', kind: event.kind || '', retryAfter: event.retry_after, message: event.message || s.tutorFailed })
            return false
          }
        }
      }
    } catch {
      if (started || partial) {
        setLive((prev) => (prev ? { ...prev, answer: partial, interrupted: true } : prev))
        return false
      }
      return null
    }
    if (restartDelay !== null) {
      // Queued before the first token: keep the typing indicator (sending
      // stays true in submit) and resume the same logical request.
      await new Promise((resolve) => setTimeout(resolve, restartDelay * 1000))
      continue
    }
    if (partial) {
      setLive((prev) => (prev ? { ...prev, answer: partial, interrupted: true } : prev))
      return false
    }
    return null
    }
  }
  const submit = async (event, overrideQuestion) => {
    event?.preventDefault()
    if (sendingRef.current || streaming) return
    const questionText = (overrideQuestion ?? question).trim()
    if (!questionText) return
    const historyPayload = messages.flatMap((item) => [
      { role: 'user', content: item.question }, { role: 'assistant', content: item.answer },
    ]).slice(-12)
    const exchange = {
      question: questionText, answer: '', source_quote: '', sources: [], web_sources: [],
      basis: '', web_search: null, feedback: '', follow_up_question: '', session_id: '', interrupted: false,
    }
    sendingRef.current = true
    setSending(true)
    setStreaming(true)
    setLive(exchange)
    setQuestion('')
    setFollowUps(null)
    try {
      if (mode === 'teach_back') {
        if (!teachCourse) {
          setLive({ ...exchange, interrupted: true })
          notify?.(tr3('Choose a course for Teach Back AI first.', 'Choisissez d’abord un cours pour Teach Back AI.', 'اختر مقرراً لـ Teach Back AI أولاً.'))
          return
        }
        const streamed = await streamChat({
          courseId: teachCourse.id, details: questionText, historyPayload,
          streamMode: 'teach_back', sessionId: teachBackSession,
        })
        if (streamed === null) {
          const data = await run('/teach-back/', { course_id: teachCourse.id, details: questionText, session_id: teachBackSession || undefined })
          if (data) {
            const completed = { question: questionText, ...data }
            setLive(completed); setResponse(completed)
            setTeachBackSession(data.session_id || teachBackSession)
            await refresh()
          } else setLive((prev) => (prev ? { ...prev, interrupted: true } : prev))
        }
        return
      }
      const streamed = await streamChat({
        courseId: course?.id || undefined, details: questionText, historyPayload, streamMode: 'tutor',
      })
      if (streamed === null) {
        const body = { details: questionText, history: historyPayload, language: lang, scope: 'all' }
        if (course?.id) body.course_id = course.id
        const data = await run('/tutor/', body)
        if (data) {
          const completed = { question: questionText, ...data }
          setLive(completed); setResponse(completed)
          await refresh()
        } else setLive((prev) => (prev ? { ...prev, interrupted: true } : prev))
      }
    } finally {
      sendingRef.current = false
      setSending(false)
      setStreaming(false)
    }
  }
  const suggest = async () => {
    const target = course || teachCourse
    if (!target) return
    const data = await run('/follow-ups/', {
      course_id: target.id, details: live?.answer || response?.answer || messages.at(-1)?.answer || '',
    })
    if (data) setFollowUps(data.items)
  }
  const startVerification = async () => {
    const target = course || teachCourse
    const feedback = live?.feedback || response?.feedback || ''
    const followUp = live?.follow_up_question || response?.follow_up_question || ''
    if (!target) return
    const data = await run('/quiz/generate/', { course_id: target.id, details: `Verification assessment after a Teach Back session in this course. Feedback given: ${feedback} Follow-up question: ${followUp} Create a short verification quiz on the same concept the student explained.` })
    if (data) { setVerification(data); setVAnswers({}); setVResult(null) }
  }
  const submitVerification = async (event) => {
    event.preventDefault()
    const qs = verification.questions || []
    const data = await run('/quiz/submit/', { quiz_id: verification.quiz_id || verification.id, answers: qs.map((_, i) => vAnswers[i]) })
    if (data) { setVResult(data); await refresh() }
  }
  const conceptsCount = course
    ? (course.analysis?.concepts?.length || 0)
    : readyCourses.reduce((total, item) => total + (item.analysis?.concepts?.length || 0), 0)
  const teachResult = live?.feedback ? live : response
  const suggestedPrompts = !course ? (lang === 'fr' ? [
    'Explique un concept important de mes cours.',
    'Compare deux idées de mes différents cours.',
    'Pose-moi une question d’entraînement.',
    'Qu’est-ce qui est nouveau ou récent sur ce sujet ?',
  ] : lang === 'ar' ? [
    'اشرح مفهوماً مهماً من مقرراتي.',
    'قارن بين فكرتين من مقررات مختلفة.',
    'اطرح عليّ سؤال تدريب قصير.',
    'ما الجديد حول هذا الموضوع؟',
  ] : [
    'Explain an important concept from my courses.',
    'Compare two ideas from my different courses.',
    'Ask me a short practice question.',
    'What is new or recent on this topic?',
  ]) : lang === 'fr' ? [
    'Explique simplement les concepts principaux de ce cours.',
    "Donne-moi une courte question d'entraînement sur ce cours.",
    'Quelles sont les erreurs fréquentes à éviter dans ce cours ?',
    'Résume ce cours pour réviser.',
  ] : lang === 'ar' ? [
    'اشرح المفاهيم الرئيسية لهذا المقرر ببساطة.',
    'أعطني سؤال تدريب قصير حول هذا المقرر.',
    'ما هي الأخطاء الشائعة التي يجب تجنبها في هذا المقرر؟',
    'لخص هذا المقرر للمراجعة.',
  ] : [
    'Explain the main concepts of this course simply.',
    'Give me a short practice question about this course.',
    'What are the most common mistakes to avoid in this course?',
    'Summarize this course for revision.',
  ]
  return <div className="tutor-layout">
    <section className="surface inner-card tutor-main">
    <div className="card-heading"><div><span className="eyebrow">{tr3('ASK AWAY', 'POSEZ VOS QUESTIONS', 'اسأل بحرية')}</span><h3>{mode === 'teach_back' ? tr3('Teach Back AI', 'Teach Back AI', 'علّم الذكاء الاصطناعي') : course ? tr3('Your course tutor', 'Votre tuteur de cours', 'مدرّس مقررك') : tr3('AI Tutor', 'Tuteur IA', 'المعلم الذكي')}</h3></div><MessageCircle size={23} className="accent-icon" /></div>
    <div className="segmented top-gap" aria-label={tr3('Tutor mode', 'Mode du tuteur', 'وضع المدرّس')}>
      <button type="button" className={mode === 'tutor' ? 'selected' : ''} aria-pressed={mode === 'tutor'} onClick={() => setMode('tutor')}>{tr3('AI Tutor', 'Tuteur IA', 'المعلم الذكي')}</button>
      <button type="button" className={mode === 'teach_back' ? 'selected' : ''} aria-pressed={mode === 'teach_back'} onClick={() => setMode('teach_back')}>{tr3('Teach Back', 'Teach Back', 'علّم')}</button>
    </div>
    {mode === 'teach_back' && !course && <div className="field top-gap"><label htmlFor="teachback-course">{tr3('Choose a course for Teach Back', 'Choisir un cours pour Teach Back', 'اختر مقرراً لـ Teach Back')}</label>
      <select id="teachback-course" value={teachCourse?.id || ''} onChange={(event) => setTeachCourseId(event.target.value)}>
        {readyCourses.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
      </select></div>}
    <p className="muted">{mode === 'teach_back'
      ? tr3('Explain the concept in your own words. The AI will ask follow-up questions and give grounded feedback.', 'Expliquez le concept avec vos propres mots. L’IA posera des questions de suivi et donnera un retour fondé sur le cours.', 'اشرح المفهوم بكلماتك. سيطرح الذكاء الاصطناعي أسئلة متابعة ويقدم ملاحظات مستندة إلى المقرر.')
      : course
        ? tr3('Ask anything — your whole course library is searched, with this course prioritized when relevant.', 'Posez vos questions — toute votre bibliothèque est recherchée, avec priorité à ce cours lorsqu’il est pertinent.', 'اسأل أي شيء — يتم البحث في مكتبتك كلها مع أولوية لهذا المقرر عند الصلة.')
        : tr3('Ask anything across all your courses, general knowledge, or the web when recent information is needed.', 'Posez vos questions sur tous vos cours, en connaissances générales ou sur le web lorsque des informations récentes sont nécessaires.', 'اسأل أي شيء عبر مقرراتك كلها أو المعرفة العامة أو الويب عند الحاجة إلى معلومات حديثة.')}</p>
    <div className="chat-feed" ref={feedRef} role="log" aria-label={tr3('Tutor conversation', 'Conversation avec le tuteur', 'محادثة المدرّس')} aria-live="polite">
      {messages.length === 0 && !live && <div className="empty-small"><Brain size={27} /><p>{tr3('Curiosity is always welcome here. Ask your first question!', 'Toutes les questions sont bienvenues. Posez la première !', 'كل الأسئلة مرحب بها. اطرح سؤالك الأول!')}</p></div>}
      {messages.map((item) => <div className="chat-pair" key={item.id}>
        <p className="chat-bubble user-bubble">{item.question}</p>
        <div className="chat-bubble ai-bubble"><span className="ai-avatar"><Sparkles size={17} /></span><div className="chat-content"><BasisBadge basis={item.basis} lang={lang} /><RichText text={item.answer} lang={lang} /><SourceReferences sources={item.sources} sourceQuote={item.source_quote} courseTitle={item.course_title || course?.title} lang={lang} /><WebSources sources={item.sources?.filter((source) => source.kind === 'web')} lang={lang} /></div></div>
      </div>)}
      {live && <div className="chat-pair">
        <p className="chat-bubble user-bubble">{live.question}</p>
        {(live.answer || sending || live.interrupted) && <div className="chat-bubble ai-bubble"><span className="ai-avatar"><Sparkles size={17} /></span><div className="chat-content">
          {sending && !live.answer
            ? <span className="typing-dots" role="status" aria-label={s.tutorThinking}><span /><span /><span /></span>
            : <><BasisBadge basis={live.basis} lang={lang} /><RichText text={live.answer} lang={lang} />
              {live.feedback ? <p><strong>{tr3('Feedback:', 'Retour :', 'ملاحظات:')}</strong> {live.feedback}</p> : null}
              {live.follow_up_question ? <p><strong>{tr3('Follow-up:', 'Suivi :', 'متابعة:')}</strong> {live.follow_up_question}</p> : null}
              <SourceReferences sources={live.sources} sourceQuote={live.source_quote} courseTitle={course?.title || teachCourse?.title} lang={lang} />
              <WebSources sources={live.web_sources} lang={lang} />
              {live.web_search?.attempted && !live.web_search.available && <p className="muted">{s.webUnavailable}</p>}
              {live.interrupted && <div className="live-error" role="status">
                <p>{s.responseInterrupted}</p>
                <button type="button" className="button outline small" disabled={sending || streaming}
                  onClick={(event) => submit(event, live.question)}>
                  <RefreshCw size={14} /> {tr3('Try again', 'Réessayer', 'حاول مجدداً')}
                </button></div>}</>}
        </div></div>}
      </div>}
    </div>
    {mode === 'tutor' && <>
      {attachments.length > 0 && <div className="attach-row" aria-label={tr3('Attached documents', 'Documents joints', 'المستندات المرفقة')}>
        {attachments.map((item) => <span className="attach-chip" key={item.id}>
          <FileText size={14} /> {item.title}
          <button type="button" className="icon-button" aria-label={`${tr3('Remove', 'Retirer', 'إزالة')} ${item.title}`} onClick={() => removeAttachment(item.id)}><X size={13} /></button>
        </span>)}
      </div>}
      <div className="attach-row">
        <label htmlFor="tutor-attach" className="button outline small"><Paperclip size={15} /> {tr3('Attach a document', 'Joindre un document', 'إرفاق مستند')}</label>
        <input id="tutor-attach" className="file-input-hidden" type="file" accept={ACCEPT_ATTR}
          onChange={(e) => { attachFile(e.target.files?.[0] || null); e.target.value = '' }} />
        <span className="muted">{tr3('Attached documents are searched together with your courses.', 'Les documents joints sont recherchés avec vos cours.', 'تُبحث المستندات المرفقة مع مقرراتك.')}</span>
      </div>
    </>}
    <form className="chat-form" onSubmit={submit}>
      <label className="sr-only" htmlFor="tutor-question">{s.tutorAskLabel}</label>
      <input id="tutor-question" value={question} maxLength={4000} required onChange={(e) => setQuestion(e.target.value)}
        placeholder={course ? s.tutorPlaceholder : tr3('Ask anything across your courses or beyond…', 'Posez une question sur vos cours ou au-delà…', 'اسأل أي شيء عبر مقرراتك أو خارجها…')} />
      <button className="button primary" type="submit" aria-label={s.sendQuestion} disabled={sending || streaming || busy || (mode === 'teach_back' && !teachCourse)}><Send size={18} /></button>
    </form>
    {(course || teachCourse) && <button className="button outline small top-gap" type="button" onClick={suggest} disabled={sending || busy}>
      <Sparkles size={16} /> {tr3('Suggest follow-up questions', 'Suggérer des questions de suivi', 'اقترح أسئلة متابعة')}
    </button>}
    {followUps?.length > 0 && <div className="followup-list" aria-label={s.suggestedFollowups}>
      {followUps.map((item, index) => <button className="followup-item" key={index} onClick={() => {
        setQuestion(item.title); document.getElementById('tutor-question')?.focus()
      }}><strong>{item.title}</strong><small>{item.detail} · “{item.source_quote}”</small></button>)}
    </div>}
    {mode === 'teach_back' && teachResult && <div className="verification-box top-gap">
      <h4>{tr3('Verification assessment', 'Évaluation de vérification', 'تقييم التحقق')}</h4>
      <p className="muted">{tr3('Turn your explanation into recorded learning evidence with a short server-graded quiz. AI feedback alone never proves mastery.', 'Transformez votre explication en preuve d’apprentissage avec un court quiz corrigé par le serveur. Le retour de l’IA ne prouve jamais à lui seul la maîtrise.', 'حوّل شرحك إلى دليل تعلم مسجل عبر اختبار قصير يصححه الخادم. ملاحظات الذكاء الاصطناعي وحدها لا تثبت الإتقان أبداً.')}</p>
      {!verification && <button className="button primary small" type="button" disabled={busy} onClick={startVerification}><FileQuestion size={15} /> {tr3('Take verification quiz', 'Passer le quiz de vérification', 'خذ اختبار التحقق')}</button>}
      {verification && !vResult && <form onSubmit={submitVerification} className="question-list">
        {(verification.questions || []).map((q, qi) => <fieldset key={qi} className="question"><legend>{q.question}</legend>
          <div className="options">{(q.options || []).map((o, oi) => <label key={oi} className={`option ${vAnswers[qi] === oi ? 'chosen' : ''}`}><input type="radio" name={`verification-${qi}`} checked={vAnswers[qi] === oi} required onChange={() => setVAnswers((old) => ({ ...old, [qi]: oi }))} /><span className="option-letter">{String.fromCharCode(65 + oi)}</span><span className="option-text">{o}</span></label>)}</div></fieldset>)}
        <button className="button primary small" type="submit">{tr3('Submit verification', 'Envoyer la vérification', 'أرسل التحقق')}</button></form>}
      {vResult && <p className="answer-explanation exp-ok"><strong>{tr3(`Verification result: ${vResult.correct} / ${vResult.total} correct.`, `Résultat de vérification : ${vResult.correct} / ${vResult.total} correctes.`, `نتيجة التحقق: ${vResult.correct} / ${vResult.total} صحيحة.`)}</strong> {tr3('Graded by the server and recorded as learning evidence.', 'Corrigé par le serveur et enregistré comme preuve d’apprentissage.', 'تم تصحيحه بواسطة الخادم وتسجيله كدليل تعلم.')}</p>}
    </div>}
    </section>
    <aside className="tutor-rail">
      <section className="surface inner-card">
        <div className="rail-heading"><BookOpen size={18} /><h3>{course ? tr3('Course Context', 'Contexte du cours', 'سياق المقرر') : tr3('Library Context', 'Contexte de la bibliothèque', 'سياق المكتبة')}</h3></div>
        {course ? <>
          <p className="rail-course"><strong>{course.title}</strong><small>{conceptsCount ? tr3(`${conceptsCount} key concepts`, `${conceptsCount} concepts clés`, `${conceptsCount} مفاهيم أساسية`) : tr3('Concepts from course analysis', 'Concepts issus de l’analyse du cours', 'مفاهيم من تحليل المقرر')}</small></p>
          <p className="rail-active"><span className="dot-ok" /> {tr3('Whole-library retrieval active', 'Recherche dans toute la bibliothèque active', 'البحث في المكتبة كلها نشط')}</p>
        </> : <>
          <p className="rail-course"><strong>{tr3(`All your courses (${readyCourses.length})`, `Tous vos cours (${readyCourses.length})`, `كل مقرراتك (${readyCourses.length})`)}</strong><small>{conceptsCount ? tr3(`${conceptsCount} key concepts`, `${conceptsCount} concepts clés`, `${conceptsCount} مفاهيم أساسية`) : tr3('General and web questions are also welcome.', 'Les questions générales et web sont aussi acceptées.', 'الأسئلة العامة وعبر الويب مرحب بها أيضاً.')}</small></p>
          <p className="rail-active"><span className="dot-ok" /> {tr3('No course selection required', 'Aucun cours à sélectionner', 'لا حاجة لاختيار مقرر')}</p>
        </>}
      </section>
      <section className="surface inner-card">
        <div className="rail-heading"><Target size={18} /><h3>{tr3('Your Learning Progress', 'Votre progression', 'تقدمك التعليمي')}</h3></div>
        <div className="rail-row"><span>{tr3('Quiz accuracy', 'Précision aux quiz', 'دقة الاختبارات')}</span><strong>{stats?.accuracy || 0}%</strong></div>
        <div className="rail-bar" role="progressbar" aria-label={tr3('Quiz accuracy', 'Précision aux quiz', 'دقة الاختبارات')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={stats?.accuracy || 0}><span style={{ width: `${stats?.accuracy || 0}%` }} /></div>
        <div className="rail-row"><span>{tr3('Quizzes completed', 'Quiz terminés', 'اختبارات مكتملة')}</span><strong>{stats?.quizzes_completed || 0}</strong></div>
        <div className="rail-row"><span>{tr3('Total XP', 'XP total', 'مجموع النقاط')}</span><strong>{stats?.xp || 0}</strong></div>
        <div className="rail-row"><span>{tr3('Day streak', 'Jours de suite', 'أيام متتالية')}</span><strong>{stats?.streak || 0}</strong></div>
      </section>
      <section className="surface inner-card">
        <div className="rail-heading"><Sparkles size={18} /><h3>{tr3('Suggested Prompts', 'Suggestions', 'اقتراحات')}</h3></div>
        <div className="rail-prompts">
          {suggestedPrompts.map((prompt) => <button key={prompt} type="button" className="rail-prompt" onClick={() => { setQuestion(prompt); document.getElementById('tutor-question')?.focus() }}><MessageCircle size={14} /> {prompt}</button>)}
        </div>
      </section>
    </aside>
  </div>
}

function CourseDetail({ course, courses = [], back, run, busy, refresh, history, results = [], notify, exportPdf, retry, initialTab = 0, user, stats, onOpenMistakes, onCorrectiveGenerated, onTabChange, onTutorModeChange, initialTutorMode = 'tutor', initialGeneratedQuiz = null }) {
  const tabIds = ['overview', 'notes', 'quiz', 'tutor', 'dna', 'mistakes']
  const tabLabels = {
    overview: ['Overview', 'Aperçu', 'نظرة عامة'],
    notes: ['Revision notes', 'Notes de révision', 'ملاحظات المراجعة'],
    quiz: ['Practice quiz', 'Quiz d’entraînement', 'اختبار تدريبي'],
    tutor: ['AI tutor', 'Tuteur IA', 'المعلم الذكي'],
    dna: ['Knowledge DNA', 'ADN des connaissances', 'خريطة المعرفة'],
    mistakes: ['Mistake Detective', "Détective d'erreurs", 'محقق الأخطاء'],
  }
  const tabLabel = (id) => {
    const labels = tabLabels[id] || [id]
    return user?.language === 'fr' ? labels[1] : user?.language === 'ar' ? labels[2] : labels[0]
  }
  const tr3 = (en, fr, ar) => (user?.language === 'fr' ? fr : user?.language === 'ar' ? ar : en)
  const [tab, setTab] = useState(tabIds[initialTab] || 'overview')
  const [tutorMode, setTutorMode] = useState(initialTutorMode === 'teach_back' ? 'teach_back' : 'tutor')
  const changeTab = (id) => { setTab(id); onTabChange?.(tabIds.indexOf(id)) }
  useEffect(() => { setTab(tabIds[initialTab] || 'overview') }, [initialTab, course.id])
  useEffect(() => { setTutorMode(initialTutorMode === 'teach_back' ? 'teach_back' : 'tutor') }, [initialTutorMode, course.id])
  const changeTutorMode = (next) => { setTutorMode(next); onTutorModeChange?.(next) }
  const [dna, setDna] = useState(null)
  const [dnaLoading, setDnaLoading] = useState(false)
  const [selectedConceptId, setSelectedConceptId] = useState(null)
  const [dnaFocusNonce, setDnaFocusNonce] = useState(0)
  const [dnaExpanded, setDnaExpanded] = useState(false)
  const [dnaSheetCollapsed, setDnaSheetCollapsed] = useState(false)
  const dnaSectionRef = useRef(null)
  const selectConcept = (id, focusGraph = false) => {
    setSelectedConceptId(id)
    if (id) setDnaSheetCollapsed(false)
    if (focusGraph && id) setDnaFocusNonce((n) => n + 1)
  }
  const toggleDnaExpand = () => {
    const next = !dnaExpanded
    setDnaExpanded(next)
    if (next) { dnaSectionRef.current?.requestFullscreen?.().catch(() => {}) }
    else if (document.fullscreenElement) { document.exitFullscreen?.().catch(() => {}) }
  }
  useEffect(() => {
    if (!dnaExpanded) return undefined
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKey = (event) => {
      if (event.key === 'Escape') {
        setDnaExpanded(false)
        if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
      }
    }
    const onFullscreenChange = () => { if (!document.fullscreenElement) setDnaExpanded(false) }
    document.addEventListener('keydown', onKey)
    document.addEventListener('fullscreenchange', onFullscreenChange)
    return () => {
      document.body.style.overflow = previousOverflow
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('fullscreenchange', onFullscreenChange)
    }
  }, [dnaExpanded])
  useEffect(() => { setSelectedConceptId(null) }, [course.id])
  const loadDna = async () => {
    setDnaLoading(true)
    try { setDna(await api(`/courses/${course.id}/knowledge-dna/`)) } catch (e) { notify(e.message) }
    finally { setDnaLoading(false) }
  }
  const generateDna = async () => {
    // Show the mapping skeleton for the whole generation (including any
    // quota waits inside run()'s bounded retry), not just the reload.
    setDnaLoading(true)
    try {
      const data = await run('/knowledge-dna/', { course_id: course.id, details: 'Extract key concepts and prerequisite relationships for this course.' })
      if (data) { await loadDna() }
    } finally { setDnaLoading(false) }
  }
  // Always reload on entering the DNA tab: concepts persist server-side
  // and mastery is recomputed from quiz evidence, so returning from the
  // quiz tab (or after a background generation finished) must resync
  // without a page reload. Cheap GET; guarded only against overlap.
  useEffect(() => { if (tab === 'dna' && !dnaLoading) loadDna() }, [tab])
  const onTabKey = (event, id) => {
    const current = tabIds.indexOf(id)
    const next = event.key === 'ArrowRight' ? (current + 1) % tabIds.length :
      event.key === 'ArrowLeft' ? (current + tabIds.length - 1) % tabIds.length : event.key === 'Home' ? 0 : event.key === 'End' ? tabIds.length - 1 : -1
    if (next >= 0) {
      event.preventDefault()
      changeTab(tabIds[next])
      event.currentTarget.parentElement.querySelectorAll('[role="tab"]')[next].focus()
    }
  }
  const dnaConcepts = dna?.concepts || []
  const selectedConcept = dnaConcepts.find((c) => String(c.id) === String(selectedConceptId)) || null
  // Backend relation direction: from_concept -> to_concept means
  // from_concept is a prerequisite to understand before to_concept.
  const selectedPrereqs = selectedConcept
    ? dnaConcepts.filter((c) => (c.relations || []).some((r) => String(r.to) === String(selectedConcept.id)))
    : []
  const selectedDependents = selectedConcept
    ? dnaConcepts.filter((c) => (selectedConcept.relations || []).some((r) => String(r.to) === String(c.id)))
    : []
  const masteryLabel = (category) => tr3(
    { consistent_recent_practice: 'consistent recent practice', developing: 'developing', needs_practice: 'needs practice', unassessed: 'not assessed yet' }[category || 'unassessed'] || (category || 'unassessed'),
    { consistent_recent_practice: 'pratique récente régulière', developing: 'en développement', needs_practice: 'à pratiquer', unassessed: 'pas encore évaluée' }[category || 'unassessed'] || (category || 'unassessed'),
    { consistent_recent_practice: 'ممارسة حديثة منتظمة', developing: 'قيد التطور', needs_practice: 'يحتاج إلى تدريب', unassessed: 'لم يُقيَّم بعد' }[category || 'unassessed'] || (category || 'unassessed'),
  )
  const analysis = course.analysis || {}
  if (course.status && course.status !== 'ready') {
    const progress = Math.round((course.progress || 0) / Math.max(course.total || 1, 1) * 100)
    const s = uiText(user?.language || 'en')
    const stage = progress < 34 ? s.analysisReading : progress < 67 ? s.analysisFinding : progress < 100 ? s.analysisPreparing : s.analysisReady
    return <>
      <button className="back-link" onClick={back}><ArrowLeft size={17} /> {tr3('Back to courses', 'Retour aux cours', 'العودة إلى المقررات')}</button>
      <div className="page-heading"><div><span className="eyebrow">{tr3('YOUR COURSE', 'VOTRE COURS', 'مقررك')}</span><h1>{course.title}</h1></div></div>
      <section className="surface inner-card" role="status" aria-live="polite">
        <div className="card-heading"><div><span className="eyebrow">{tr3('YOUR COURSE IS SAFE', 'VOTRE COURS EST EN SÉCURITÉ', 'مقررك آمن')}</span>
          <h3>{course.status === 'failed' ? s.analysisFailedTitle : stage}</h3></div>
          {course.status !== 'failed' && <AiDots />}</div>
        <div className="progress-track" role="progressbar" aria-label={tr3('Course analysis progress', 'Progression de l’analyse du cours', 'تقدم تحليل المقرر')}
          aria-valuenow={course.progress || 0} aria-valuemin={0} aria-valuemax={course.total || 1}>
          <div style={{ width: `${progress}%` }} /></div>
        {course.status === 'failed'
          ? <><p className="muted">{s.analysisFailedBody}</p>
            <button className="button primary" onClick={() => retry(course.id)}>{s.retryPrepare} <ArrowRight size={16} /></button></>
          : <><p><strong>{progress}%</strong> · {stage}</p>
            {course.status === 'queued' && course.error_code
              ? <p className="muted">{localizedError({ code: course.error_code, retryAfter: course.retry_after }, user?.language || 'en', '')}</p>
              : <p className="muted">{s.analysisWaiting}</p>}</>}
      </section>
    </>
  }
  return <>
    <button className="back-link" onClick={back}><ArrowLeft size={17} /> {tr3('Back to courses', 'Retour aux cours', 'العودة إلى المقررات')}</button>
    <div className="course-band">
    <div className="page-heading course-band-head"><div><span className="eyebrow">{tr3('COURSE WORKSPACE', 'ESPACE DU COURS', 'فضاء المقرر')}</span><h1>{course.title}</h1>
      <p>{tr3('Your course, distilled into the things that matter most.', 'Votre cours, distillé en l’essentiel.', 'مقررك مختصراً في أهم ما فيه.')}</p>
      <div className="course-chips"><span><BookOpen size={13} /> {analysis.concepts?.length || 0} {tr3('key concepts', 'concepts clés', 'مفاهيم أساسية')}</span><span><FileQuestion size={13} /> {course.quizzes?.length || 0} {tr3('quizzes', 'quiz', 'اختبارات')}</span></div></div>
      <div className="action-row"><button className="button outline" aria-current={tab === 'tutor' ? 'page' : undefined} onClick={() => changeTab('tutor')}>{tr3('AI tutor', 'Tuteur IA', 'المعلم الذكي')}</button><button className="button outline" onClick={async () => { await run(`/courses/${course.id}/reanalyze/`, {}); await refresh() }}><RefreshCw size={15} /> {uiText(user?.language || 'en').refreshAnalysis}</button><button className="button outline" onClick={() => {
        const key = `studypilot.offline.${user?.username || 'anon'}`
        const existing = JSON.parse(localStorage.getItem(key) || '{"courses":{}}')
        existing.courses = existing.courses || {}
        existing.courses[course.id] = { id: course.id, title: course.title, saved_at: new Date().toISOString() }
        localStorage.setItem(key, JSON.stringify(existing))

      }}>{tr3('Save offline', 'Enregistrer hors ligne', 'حفظ دون اتصال')}</button><span className="heading-icon"><BookOpen size={28} /></span></div></div>
    <div className="tabs" role="tablist" aria-label={tr3('Course sections', 'Sections du cours', 'أقسام المقرر')}>
      {tabIds.map((id) => { const label = tabLabel(id); return (
        <button key={id} id={`course-tab-${id}`} type="button" role="tab" aria-selected={tab === id}
          aria-current={tab === id ? 'page' : undefined}
          aria-controls="course-panel" tabIndex={tab === id ? 0 : -1} className={tab === id ? 'tabs-btn active' : 'tabs-btn'}
          onKeyDown={(event) => onTabKey(event, id)} onClick={() => changeTab(id)}>{label}</button>);})}</div>
    </div>
    <div id="course-panel" role="tabpanel" aria-labelledby={`course-tab-${tab}`} tabIndex={0}>
    {tab === 'overview' && <div className="course-content-grid">
      <section className="surface inner-card"><div className="card-heading"><div><span className="eyebrow">{tr3('THE BIG PICTURE', 'L’ESSENTIEL', 'الصورة العامة')}</span><h3>{tr3('Course summary', 'Résumé du cours', 'ملخص المقرر')}</h3></div>
        <button className="icon-button" onClick={() => exportPdf('summary', course.id)} aria-label={tr3('Download course summary PDF', 'Télécharger le résumé du cours en PDF', 'تنزيل ملخص المقرر PDF')}><Download size={18} /></button></div>
        {analysis.sections?.length > 1
          ? analysis.sections.map((section) => <article className="note-row" key={section.number}>
            <span className="note-bullet">{section.number}</span><div>
              <h4>{tr3('Section', 'Section', 'القسم')} {section.number}</h4><RichText text={section.summary} lang={user?.language || 'en'} />
              <small>{tr3('Based on', 'Basé sur', 'المصدر')}: “{section.source_quote}”</small>
            </div></article>)
          : <><RichText text={analysis.summary} lang={user?.language || 'en'} /><p className="source-line">{tr3('Based on', 'Basé sur', 'المصدر')}: “{analysis.source_quote}”</p></>}</section>
      <section className="surface inner-card"><div className="card-heading"><div><span className="eyebrow">{tr3('REMEMBER THESE', 'À RETENIR', 'تذكّر هذه')}</span><h3>{tr3('Key concepts', 'Concepts clés', 'المفاهيم الأساسية')}</h3></div><Sparkles size={21} className="accent-icon" /></div>
        <div className="concept-list">{analysis.concepts?.map((concept, index) => <article key={index}>
          <span className="concept-number">{String(index + 1).padStart(2, '0')}</span>
          <div><h4>{concept.title}</h4><RichText text={concept.detail} lang={user?.language || 'en'} /><small>“{concept.source_quote}”</small></div></article>)}</div></section>
    </div>}
    {tab === 'notes' && <section className="surface inner-card"><div className="card-heading"><div><span className="eyebrow">{tr3('YOUR STUDY COMPANION', 'VOTRE COMPAGNON DE RÉVISION', 'رفيق مراجعتك')}</span><h3>{tr3('Revision notes', 'Notes de révision', 'ملاحظات المراجعة')}</h3></div>
      <button className="button outline small" onClick={() => exportPdf('notes', course.id)}><Download size={16} /> {tr3('Download PDF', 'Télécharger le PDF', 'تنزيل PDF')}</button></div>
      {analysis.revision_notes?.map((note, index) => <article className="note-row" key={index}>
        <span className="note-bullet">{index + 1}</span><div><h4>{note.title}</h4><RichText text={note.detail} lang={user?.language || 'en'} /><small>{tr3('From your course', 'Tiré de votre cours', 'من مقررك')}: “{note.source_quote}”</small></div></article>)}
      {analysis.key_definitions?.length > 0 && <>
        <div className="card-heading top-gap"><div><span className="eyebrow">{tr3('SAY IT IN ONE BREATH', 'EN UNE PHRASE', 'في جملة واحدة')}</span><h3>{tr3('Key definitions', 'Définitions clés', 'التعريفات الأساسية')}</h3></div></div>
        {analysis.key_definitions.map((def, index) => <article className="note-row" key={index}>
          <span className="note-bullet">{index + 1}</span><div><h4>{def.term}</h4><RichText text={def.definition} lang={user?.language || 'en'} /><small>{tr3('From your course', 'Tiré de votre cours', 'من مقررك')}: “{def.source_quote}”</small></div></article>)}
      </>}</section>}
    {tab === 'quiz' && <QuizPanel course={course} run={run} busy={busy} refresh={refresh} notify={notify} user={user} initialGenerated={initialGeneratedQuiz} onOpenMistakes={onOpenMistakes} />}
    {tab === 'tutor' && <TutorPanel course={course} courses={courses} history={history} run={run} busy={busy} refresh={refresh} notify={notify} stats={stats} lang={user?.language || 'en'} mode={tutorMode} onModeChange={changeTutorMode} />}
    {tab === 'dna' && <section ref={dnaSectionRef} className={`surface inner-card dna-section${dnaExpanded ? ' dna-expanded' : ''}`}>
      <div className="card-heading"><div><span className="eyebrow">{tr3('KNOWLEDGE DNA', 'ADN DES CONNAISSANCES', 'خريطة المعرفة')}</span><h3>{tr3('Concept map', 'Carte des concepts', 'خريطة المفاهيم')}</h3></div>
        <button className="button outline small" onClick={generateDna} disabled={busy || dnaLoading}><Sparkles size={16} /> {dna?.concepts?.length ? tr3('Refresh Knowledge DNA', 'Actualiser l’ADN des connaissances', 'تحديث خريطة المعرفة') : tr3('Generate Knowledge DNA', 'Générer l’ADN des connaissances', 'أنشئ خريطة المعرفة')}</button></div>
      <p className="muted">{tr3('Concepts and prerequisites are grounded in this course. Mastery is based on recorded evidence only.', 'Les concepts et prérequis sont fondés sur ce cours. La maîtrise repose uniquement sur des preuves enregistrées.', 'المفاهيم والمتطلبات مستندة إلى هذا المقرر. يعتمد الإتقان على الأدلة المسجلة فقط.')}</p>
      {dnaLoading && <div role="status"><p className="muted">{uiText(user?.language || 'en').dnaLoading}</p><SkeletonLines count={4} /></div>}
      {!dnaLoading && !dna?.concepts?.length && <div className="empty-small"><Brain size={27} /><p>{tr3('No Knowledge DNA yet. Generate it to see concepts and prerequisites. Mastery levels appear after you complete a quiz.', 'Aucun ADN des connaissances pour le moment. Générez-le pour voir les concepts et prérequis. Les niveaux de maîtrise apparaîtront après un quiz.', 'لا توجد خريطة معرفة بعد. أنشئها لترى المفاهيم والمتطلبات. ستظهر مستويات الإتقان بعد إكمال اختبار.')}</p></div>}
      {!!dna?.concepts?.length && dna.concepts.every((c) => !(c.mastery?.evidence_count)) && <p className="muted">{tr3('Mastery levels appear after you complete a quiz on this course.', 'Les niveaux de maîtrise apparaîtront après un quiz sur ce cours.', 'ستظهر مستويات الإتقان بعد إكمال اختبار في هذا المقرر.')}</p>}
      {!!dna?.concepts?.length && <><div className="dna-layout">
        <DnaGraph concepts={dna.concepts} selectedId={selectedConceptId} focusNonce={dnaFocusNonce}
          onSelect={(id) => selectConcept(id)} onToggleExpand={toggleDnaExpand} expanded={dnaExpanded} tr3={tr3} />
        <aside id="dna-detail" className={`dna-detail${selectedConcept ? '' : ' dna-detail-empty'}${dnaSheetCollapsed ? ' collapsed' : ''}`} aria-live="polite">
          {selectedConcept ? <>
            <div className="dna-detail-head">
              <h4>{selectedConcept.title}</h4>
              <span className="dna-detail-actions">
                <button type="button" className="icon-button dna-detail-toggle" aria-expanded={!dnaSheetCollapsed}
                  aria-label={dnaSheetCollapsed ? tr3('Expand details', 'Déplier les détails', 'توسيع التفاصيل') : tr3('Collapse details', 'Replier les détails', 'طي التفاصيل')}
                  onClick={() => setDnaSheetCollapsed((v) => !v)}><ChevronDown size={18} style={{ transform: dnaSheetCollapsed ? 'rotate(180deg)' : 'none' }} /></button>
                <button type="button" className="icon-button" aria-label={tr3('Clear selection', 'Effacer la sélection', 'مسح التحديد')} onClick={() => selectConcept(null)}><X size={17} /></button>
              </span>
            </div>
            {!dnaSheetCollapsed && <>
            {selectedConcept.detail ? <RichText text={selectedConcept.detail} lang={user?.language || 'en'} /> : <p className="muted">{tr3('No description stored for this concept.', 'Aucune description enregistrée pour ce concept.', 'لا وصف محفوظ لهذا المفهوم.')}</p>}
            <div className="dna-mastery-row">
              <span className="dna-mastery-pill"><i style={{ background: ({ consistent_recent_practice: '#22c55e', developing: '#eab308', needs_practice: '#ef4444', unassessed: '#64748b' })[selectedConcept.mastery?.category] || '#64748b' }} />{masteryLabel(selectedConcept.mastery?.category)}</span>
              <span className="muted">{tr3('Evidence', 'Preuves', 'الأدلة')}: {selectedConcept.mastery?.evidence_count || 0} · {tr3('Correct', 'Correctes', 'صحيحة')}: {selectedConcept.mastery?.observed_correct || 0}</span>
            </div>
            {selectedPrereqs.length > 0 && <div className="dna-detail-group"><strong>{tr3('Prerequisites (understand first)', 'Prérequis (à maîtriser d’abord)', 'متطلبات سابقة (افهمها أولاً)')}</strong>
              <div className="dna-chip-row">{selectedPrereqs.map((c) => <button key={c.id} type="button" className="dna-chip" onClick={() => selectConcept(String(c.id), true)}>{c.title}</button>)}</div></div>}
            {selectedDependents.length > 0 && <div className="dna-detail-group"><strong>{tr3('Leads to (dependent concepts)', 'Mène à (concepts dépendants)', 'يؤدي إلى (مفاهيم تابعة)')}</strong>
              <div className="dna-chip-row">{selectedDependents.map((c) => <button key={c.id} type="button" className="dna-chip" onClick={() => selectConcept(String(c.id), true)}>{c.title}</button>)}</div></div>}
            {(selectedConcept.relations || []).length > selectedDependents.length && <div className="dna-detail-group"><strong>{tr3('Linked concepts', 'Concepts liés', 'مفاهيم مرتبطة')}</strong>
              <div className="dna-chip-row">{(selectedConcept.relations || []).filter((r) => !selectedDependents.some((d) => String(d.id) === String(r.to))).map((r, ri) => <button key={ri} type="button" className="dna-chip" onClick={() => selectConcept(String(r.to), true)}>{r.to_title}</button>)}</div></div>}
            {selectedConcept.source_quote && <details className="dna-quote-details"><summary>{tr3('Source evidence', 'Preuve source', 'دليل المصدر')}</summary><blockquote className="dna-quote"><p>“{selectedConcept.source_quote}”</p></blockquote></details>}
            {['needs_practice', 'developing'].includes(selectedConcept.mastery?.category) && <button type="button" className="button outline small top-gap" onClick={() => changeTab('quiz')}><Target size={14} /> {tr3('Practice', 'Pratiquer', 'تدرّب على')} {selectedConcept.title}</button>}
            </>}
          </> : <><h4>{tr3('Concept details', 'Détails du concept', 'تفاصيل المفهوم')}</h4>
            <p className="muted">{tr3('Select a node in the graph or a concept card below to see its definition, prerequisites and mastery.', 'Sélectionnez un nœud du graphe ou une carte ci-dessous pour voir sa définition, ses prérequis et sa maîtrise.', 'حدد عقدة في الرسم أو بطاقة مفهوم أدناه لعرض تعريفها ومتطلباتها ومستوى إتقانها.')}</p></>}
        </aside>
      </div>
      <div className="concept-list">{dna.concepts.map((concept, index) => <article key={concept.id} id={`dna-concept-${index}`}
        className={`note-row dna-card${String(concept.id) === String(selectedConceptId) ? ' selected' : ''}`}
        onClick={() => selectConcept(String(concept.id), true)}>
        <span className="note-bullet"><Brain size={14} /></span>
        <div>
          <h4>{concept.title}</h4>
          <RichText text={concept.detail} lang={user?.language || 'en'} />
          <small>{tr3('Source', 'Source', 'المصدر')}: “{concept.source_quote}”</small>
          <p className="muted"><strong>{tr3('Mastery', 'Maîtrise', 'الإتقان')}:</strong> {masteryLabel(concept.mastery?.category)} · {tr3('Evidence', 'Preuves', 'الأدلة')}: {concept.mastery?.evidence_count || 0} · {tr3('Correct', 'Correctes', 'صحيحة')}: {concept.mastery?.observed_correct || 0}</p>
          {['needs_practice', 'developing'].includes(concept.mastery?.category) && <button type="button" className="button outline small top-gap" onClick={() => changeTab('quiz')}><Target size={14} /> {tr3('Practice', 'Pratiquer', 'تدرّب على')} {concept.title}</button>}
          {concept.relations?.length > 0 && <p className="muted"><strong>{tr3('Prerequisites/links', 'Prérequis/liens', 'المتطلبات/الروابط')}:</strong> {concept.relations.map(r => `${r.to_title} (${r.type})`).join(', ')}</p>}
        </div>
      </article>)}</div></>}
    </section>}
    {tab === 'mistakes' && <MistakeDetectivePage lang={user?.language || 'en'} run={run} busy={busy} notify={notify} embedded
      lockedCourseId={course.id} initialCourseId={course.id}
      initialAttemptId={results.find((result) => result.course_id === course.id && result.total > result.correct)?.id || ''}
      onCorrectiveGenerated={onCorrectiveGenerated}
      onOpenCourse={(id, tabIndex) => { if (id === course.id) changeTab(tabIds[tabIndex] || 'quiz') }} />}
    </div>
  </>
}

function SearchPage({ query, setQuery, results, perform, busy, open, lang = 'en' }) {
  const tr3 = (en, fr, ar) => (lang === 'fr' ? fr : lang === 'ar' ? ar : en)
  const inputRef = useRef(null)
  const [typeFilter, setTypeFilter] = useState('all')
  useEffect(() => { inputRef.current?.focus() }, [])
  const typeGroups = [
    ['all', tr3('All', 'Tous', 'الكل'), () => true],
    ['course', tr3('Courses', 'Cours', 'المقررات'), (i) => i.type === 'course' || i.type === 'summary'],
    ['notes', tr3('Notes', 'Notes', 'الملاحظات'), (i) => i.type === 'notes'],
    ['quiz', tr3('Quizzes', 'Quiz', 'الاختبارات'), (i) => i.type === 'quiz'],
    ['conversation', tr3('Tutor chats', 'Discussions avec le tuteur', 'محادثات المعلم'), (i) => i.type === 'conversation'],
  ]
  const visibleResults = (results || []).filter((item) => (typeGroups.find(([k]) => k === typeFilter) || typeGroups[0])[2](item))
  return <><div className="course-band"><div className="page-heading course-band-head"><div><span className="eyebrow">{tr3('FIND YOUR NEXT ANSWER', 'TROUVEZ VOTRE PROCHAINE RÉPONSE', 'ابحث عن إجابتك التالية')}</span><h1>{tr3('Search everything', 'Tout rechercher', 'ابحث في كل شيء')}</h1>
    <p>{tr3('One place to find courses, notes, quizzes and tutor conversations.', 'Un seul endroit pour trouver cours, notes, quiz et conversations avec le tuteur.', 'مكان واحد للعثور على المقررات والملاحظات والاختبارات ومحادثات المعلم.')}</p></div><span className="heading-icon"><Search size={28} /></span></div></div>
    <form className="surface search-box" onSubmit={(event) => { event.preventDefault(); perform(query) }} role="search">
      <label htmlFor="global-search" className="sr-only">{tr3('Search your learning materials', 'Rechercher dans vos supports', 'ابحث في موادك التعليمية')}</label><Search size={22} />
      <input id="global-search" ref={inputRef} type="search" value={query} onChange={(e) => setQuery(e.target.value)}
        minLength={2} maxLength={100} required placeholder={tr3('Search a concept, course, question...', 'Rechercher un concept, un cours, une question...', 'ابحث عن مفهوم أو مقرر أو سؤال...')} />
      <button className="button primary" type="submit">{tr3('Search', 'Rechercher', 'بحث')} <ArrowRight size={16} /></button></form>
    <div className="section-heading"><div><span className="eyebrow">{tr3('YOUR RESULTS', 'VOS RÉSULTATS', 'نتائجك')}</span><h2>{results ? tr3(`${results.length} matches found`, `${results.length} résultats trouvés`, `${results.length} نتيجة`) : tr3('Everything in reach', 'Tout est à portée de main', 'كل شيء في متناول يدك')}</h2></div></div>
    {results?.length > 1 && <div className="search-chips" role="group" aria-label={tr3('Filter results by type', 'Filtrer les résultats par type', 'تصفية النتائج حسب النوع')}>
      {typeGroups.filter(([, , test]) => typeFilter === 'all' || results.some(test)).map(([key, label]) => (
        <button key={key} type="button" className={typeFilter === key ? 'search-chip selected' : 'search-chip'}
          aria-pressed={typeFilter === key} onClick={() => setTypeFilter(key)}>{label}</button>))}
    </div>}
    {results?.length ? <div className="search-results">{visibleResults.map((item, index) =>
      <button className="result-row" key={`${item.type}-${item.course_id}-${index}`} onClick={() => open(item)}>
        <span className="result-icon">{item.type === 'quiz' ? <FileQuestion size={21} /> :
          item.type === 'conversation' ? <MessageCircle size={21} /> : <BookOpen size={21} />}</span>
        <span><span className="result-category">{item.type}</span><strong>{item.title}</strong><small>{item.snippet}</small></span>
        <ArrowRight size={18} /></button>)}</div> : <div className="empty-state"><Search size={34} />
      <h3>{results ? tr3('No matches just yet', 'Aucun résultat pour le moment', 'لا نتائج بعد') : tr3('Your knowledge is a search away', 'Vos connaissances à une recherche', 'معرفتك على بعد بحث')}</h3>
      <p>{results ? tr3('Try another keyword or a shorter phrase.', 'Essayez un autre mot-clé ou une expression plus courte.', 'جرّب كلمة أخرى أو عبارة أقصر.') : tr3('Search across all your saved learning materials.', 'Recherchez dans tous vos supports enregistrés.', 'ابحث في جميع موادك المحفوظة.')}</p></div>}
  </>
}

function MistakeDetectivePage({ lang = 'en', run, busy, notify, initialCourseId = '', initialAttemptId = '', lockedCourseId = '', embedded = false, onCorrectiveGenerated, onOpenCourse }) {
  const copy = {
    en: {
      eyebrow: 'LEARN FROM EVERY ANSWER', title: 'Mistake Detective', intro: 'Review the answers you missed, understand what may have misled you, and practice the exact idea again.',
      chooseCourse: 'Course', chooseAttempt: 'Completed quiz attempt', loading: 'Loading your saved quiz analysis…', loadError: 'We could not load this analysis. Please try again.', retry: 'Try again',
      noAttemptsTitle: 'No completed quiz yet', noAttemptsBody: 'Complete a quiz first. Your incorrect answers will then appear here for review.', openCourses: 'Open my courses',
      score: 'Quiz score', correct: 'correct', mistakes: 'mistakes to review', diagnosed: 'with a saved diagnosis', noWrongTitle: 'No mistakes in this attempt', noWrongBody: 'Every answer in this attempt was correct. Choose another attempt to review its mistakes.',
      corrected: 'corrected', remaining: 'remaining', statusUnresolved: 'Unresolved', statusInProgress: 'In progress', statusCorrected: 'Corrected', correctiveAttempt: 'corrective practice', originalAttempt: 'original quiz', backToOriginal: 'Back to original quiz',
      question: 'Question', yourAnswer: 'Your answer', correctAnswer: 'Correct answer', why: 'Why this is correct', source: 'Course source',
      misconception: 'Possible misconception', diagnosisMissing: 'No diagnosis saved yet', diagnosisMissingBody: 'The explanation and source below come from your saved quiz. Generate a provisional hypothesis only when you want one.',
      diagnose: 'Diagnose this mistake', diagnosing: 'Diagnosing…', savedDiagnosis: 'Saved diagnosis loaded.', diagnosisReady: 'Diagnosis ready and saved.',
      recommendations: 'Targeted review', reviewSource: 'Review the source passage', practice: 'Corrective practice', practiceReady: 'Corrective practice is ready in the quiz tab.', openCourse: 'Open course quiz', attempt: 'Attempt',
      citationUnavailable: 'No source quote was stored with this question.',
    },
    fr: {
      eyebrow: 'APPRENDRE DE CHAQUE RÉPONSE', title: "Détective d'erreurs", intro: 'Revoyez les réponses manquées, comprenez ce qui a pu vous induire en erreur, puis retravaillez l’idée exacte.',
      chooseCourse: 'Cours', chooseAttempt: 'Tentative de quiz terminée', loading: 'Chargement de l’analyse de votre quiz enregistré…', loadError: 'Nous n’avons pas pu charger cette analyse. Veuillez réessayer.', retry: 'Réessayer',
      noAttemptsTitle: 'Aucun quiz terminé pour le moment', noAttemptsBody: 'Terminez d’abord un quiz. Vos réponses incorrectes apparaîtront ensuite ici pour révision.', openCourses: 'Ouvrir mes cours',
      score: 'Score du quiz', correct: 'correctes', mistakes: 'erreurs à revoir', diagnosed: 'avec un diagnostic enregistré', noWrongTitle: 'Aucune erreur dans cette tentative', noWrongBody: 'Toutes les réponses de cette tentative sont correctes. Choisissez une autre tentative pour revoir ses erreurs.',
      corrected: 'corrigées', remaining: 'restantes', statusUnresolved: 'Non résolue', statusInProgress: 'En cours', statusCorrected: 'Corrigée', correctiveAttempt: 'exercice correctif', originalAttempt: 'quiz original', backToOriginal: 'Retour au quiz original',
      question: 'Question', yourAnswer: 'Votre réponse', correctAnswer: 'Bonne réponse', why: 'Pourquoi c’est correct', source: 'Source du cours',
      misconception: 'Idée reçue possible', diagnosisMissing: 'Aucun diagnostic enregistré', diagnosisMissingBody: 'L’explication et la source ci-dessous proviennent de votre quiz enregistré. Générez une hypothèse provisoire seulement si vous le souhaitez.',
      diagnose: 'Analyser cette erreur', diagnosing: 'Analyse…', savedDiagnosis: 'Diagnostic enregistré chargé.', diagnosisReady: 'Diagnostic prêt et enregistré.',
      recommendations: 'Révision ciblée', reviewSource: 'Revoir le passage source', practice: 'Exercice correctif', practiceReady: 'L’exercice correctif est prêt dans l’onglet Quiz.', openCourse: 'Ouvrir le quiz du cours', attempt: 'Tentative',
      citationUnavailable: 'Aucune citation source n’est enregistrée pour cette question.',
    },
    ar: {
      eyebrow: 'تعلّم من كل إجابة', title: 'محقق الأخطاء', intro: 'راجع الإجابات التي أخطأت فيها، وافهم ما قد يكون ضلّلك، ثم تدرّب على الفكرة نفسها مجدداً.',
      chooseCourse: 'المقرر', chooseAttempt: 'محاولة اختبار مكتملة', loading: 'جارٍ تحميل تحليل الاختبار المحفوظ…', loadError: 'تعذر تحميل هذا التحليل. يرجى المحاولة مجدداً.', retry: 'حاول مجدداً',
      noAttemptsTitle: 'لا يوجد اختبار مكتمل بعد', noAttemptsBody: 'أكمل اختباراً أولاً. ستظهر إجاباتك الخاطئة هنا بعد ذلك للمراجعة.', openCourses: 'افتح مقرراتي',
      score: 'نتيجة الاختبار', correct: 'صحيحة', mistakes: 'أخطاء للمراجعة', diagnosed: 'بتشخيص محفوظ', noWrongTitle: 'لا أخطاء في هذه المحاولة', noWrongBody: 'كل إجابات هذه المحاولة صحيحة. اختر محاولة أخرى لمراجعة أخطائها.',
      corrected: 'تم تصحيحها', remaining: 'المتبقية', statusUnresolved: 'غير محلولة', statusInProgress: 'قيد التدريب', statusCorrected: 'تم تصحيحها', correctiveAttempt: 'تدريب تصحيحي', originalAttempt: 'اختبار أصلي', backToOriginal: 'عودة إلى الاختبار الأصلي',
      question: 'سؤال', yourAnswer: 'إجابتك', correctAnswer: 'الإجابة الصحيحة', why: 'لماذا هذه هي الإجابة الصحيحة', source: 'مصدر المقرر',
      misconception: 'تصور خاطئ محتمل', diagnosisMissing: 'لا يوجد تشخيص محفوظ بعد', diagnosisMissingBody: 'الشرح والمصدر أدناه محفوظان من اختبارك. أنشئ فرضية مؤقتة فقط عند الحاجة إليها.',
      diagnose: 'شخّص هذا الخطأ', diagnosing: 'جارٍ التشخيص…', savedDiagnosis: 'تم تحميل التشخيص المحفوظ.', diagnosisReady: 'التشخيص جاهز ومحفوظ.',
      recommendations: 'مراجعة موجهة', reviewSource: 'راجع المقطع المصدر', practice: 'تدريب تصحيحي', practiceReady: 'التدريب التصحيحي جاهز في تبويب الاختبار.', openCourse: 'افتح اختبار المقرر', attempt: 'محاولة',
      citationUnavailable: 'لا يوجد مصدر محفوظ لهذا السؤال.',
    },
  }[lang] || {}
  const enCopy = {
    eyebrow: 'LEARN FROM EVERY ANSWER', title: 'Mistake Detective', intro: 'Review the answers you missed, understand what may have misled you, and practice the exact idea again.',
    chooseCourse: 'Course', chooseAttempt: 'Completed quiz attempt', loading: 'Loading your saved quiz analysis…', loadError: 'We could not load this analysis. Please try again.', retry: 'Try again',
    noAttemptsTitle: 'No completed quiz yet', noAttemptsBody: 'Complete a quiz first. Your incorrect answers will then appear here for review.', openCourses: 'Open my courses',
    score: 'Quiz score', correct: 'correct', mistakes: 'mistakes to review', diagnosed: 'with a saved diagnosis', noWrongTitle: 'No mistakes in this attempt', noWrongBody: 'Every answer in this attempt was correct. Choose another attempt to review its mistakes.',
    corrected: 'corrected', remaining: 'remaining', statusUnresolved: 'Unresolved', statusInProgress: 'In progress', statusCorrected: 'Corrected', correctiveAttempt: 'corrective practice', originalAttempt: 'original quiz', backToOriginal: 'Back to original quiz',
    question: 'Question', yourAnswer: 'Your answer', correctAnswer: 'Correct answer', why: 'Why this is correct', source: 'Course source',
    misconception: 'Possible misconception', diagnosisMissing: 'No diagnosis saved yet', diagnosisMissingBody: 'The explanation and source below come from your saved quiz. Generate a provisional hypothesis only when you want one.',
    diagnose: 'Diagnose this mistake', diagnosing: 'Diagnosing…', savedDiagnosis: 'Saved diagnosis loaded.', diagnosisReady: 'Diagnosis ready and saved.',
    recommendations: 'Targeted review', reviewSource: 'Review the source passage', practice: 'Corrective practice', practiceReady: 'Corrective practice is ready in the quiz tab.', openCourse: 'Open course quiz', attempt: 'Attempt',
    citationUnavailable: 'No source quote was stored with this question.',
  }
  const c = (key) => copy[key] || enCopy[key]
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [selectedCourseId, setSelectedCourseId] = useState(lockedCourseId || initialCourseId || '')
  const [selectedAttemptId, setSelectedAttemptId] = useState(initialAttemptId || '')
  const [diagnoses, setDiagnoses] = useState({})
  const [diagnosingIndex, setDiagnosingIndex] = useState(null)
  const [practicingIndex, setPracticingIndex] = useState(null)

  const load = async (attemptId = '', courseId = '') => {
    setLoading(true)
    setLoadError('')
    const params = new URLSearchParams()
    if (attemptId) params.set('attempt_id', attemptId)
    if (courseId) params.set('course_id', courseId)
    try {
      const response = await api(`/mistake-detective/${params.toString() ? `?${params}` : ''}`)
      setData(response)
      setDiagnoses({})
      if (response.selected_attempt) {
        setSelectedCourseId(lockedCourseId || response.selected_attempt.course_id)
        setSelectedAttemptId(response.selected_attempt.id)
      } else {
        setSelectedAttemptId('')
        if (!lockedCourseId) setSelectedCourseId(courseId || '')
      }
    } catch (error) {
      setLoadError(studentText(error.message, lang))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load(initialAttemptId, lockedCourseId || initialCourseId) }, [initialAttemptId, initialCourseId, lockedCourseId])

  const selectedAttempt = data?.selected_attempt || null
  const courseAttempts = (data?.attempts || []).filter((attempt) => !selectedCourseId || attempt.course_id === selectedCourseId)
  const chooseCourse = (courseId) => {
    setSelectedCourseId(courseId)
    // Prefer the latest ORIGINAL attempt with mistakes: corrective
    // attempts must not replace it as the default view.
    const next = (data?.attempts || []).find((attempt) => attempt.course_id === courseId && attempt.wrong_count > 0 && !attempt.is_corrective)
      || (data?.attempts || []).find((attempt) => attempt.course_id === courseId && attempt.wrong_count > 0)
      || (data?.attempts || []).find((attempt) => attempt.course_id === courseId && !attempt.is_corrective)
      || (data?.attempts || []).find((attempt) => attempt.course_id === courseId)
    if (next) load(next.id, courseId)
    else load('', courseId)
  }
  const chooseAttempt = (attemptId) => {
    setSelectedAttemptId(attemptId)
    load(attemptId, selectedCourseId)
  }
  const diagnose = async (item) => {
    if (!selectedAttempt) return
    setDiagnosingIndex(item.question_index)
    const result = await run('/mistake-diagnosis/', {
      course_id: selectedAttempt.course_id, attempt_id: selectedAttempt.id,
      question_index: item.question_index, language: lang,
    })
    if (result) {
      setDiagnoses((old) => ({ ...old, [item.question_index]: result }))
    }
    setDiagnosingIndex(null)
  }
  const practice = async (item) => {
    if (!selectedAttempt) return
    setPracticingIndex(item.question_index)
    const result = await run('/quiz/corrective/', {
      course_id: selectedAttempt.course_id, question_count: 4, difficulty: 'mixed', coverage: 'weak_points',
      attempt_id: selectedAttempt.id, question_index: item.question_index,
      mistake_case_id: diagnoses[item.question_index]?.mistake_case_id || item.diagnosis?.id || undefined,
      details: `Corrective practice: create questions that address the same concept as this missed question, without repeating it verbatim. Missed question: ${item.question} Selected answer: ${item.selected_text} Correct answer: ${item.correct_text} Explanation: ${item.explanation}`,
    })
    if (result?.quiz_id && onCorrectiveGenerated) {
      onCorrectiveGenerated(result, selectedAttempt.course_id)
    }
    setPracticingIndex(null)
  }

  return <>
    <div className="page-heading"><div><span className="eyebrow">{c('eyebrow')}</span>{embedded ? <h2>{c('title')}</h2> : <h1>{c('title')}</h1>}<p>{c('intro')}</p></div><span className="heading-icon"><FileQuestion size={28} /></span></div>
    {loading && !data && <section className="surface inner-card" role="status" aria-live="polite"><p className="muted">{c('loading')}</p><SkeletonLines count={4} /></section>}
    {loadError && <section className="surface inner-card" role="alert"><h2>{c('loadError')}</h2><button type="button" className="button primary" onClick={() => load(selectedAttemptId, selectedCourseId)}>{c('retry')}</button></section>}
    {data && !selectedAttempt && <section className="surface inner-card empty-state"><FileQuestion size={34} /><h2>{lockedCourseId ? c('noWrongTitle') : c('noAttemptsTitle')}</h2><p>{lockedCourseId ? c('noWrongBody') : c('noAttemptsBody')}</p>
      {!lockedCourseId && onOpenCourse && <button type="button" className="button primary top-gap" onClick={() => onOpenCourse(data.courses?.[0]?.id || '', 2)}>{c('openCourses')}</button>}</section>}
    {data && selectedAttempt && <>
      <section className="surface inner-card" aria-labelledby="mistake-selectors">
        <h2 id="mistake-selectors" className="sr-only">{c('chooseCourse')} · {c('chooseAttempt')}</h2>
        <div className="mistake-selectors">
          {!lockedCourseId && <div className="field"><label htmlFor="mistake-course">{c('chooseCourse')}</label>
            <select id="mistake-course" value={selectedCourseId} onChange={(event) => chooseCourse(event.target.value)}>
              {(data.courses || []).map((course) => <option key={course.id} value={course.id}>{course.title}</option>)}
            </select></div>}
          <div className="field"><label htmlFor="mistake-attempt">{c('chooseAttempt')}</label>
            <select id="mistake-attempt" value={selectedAttemptId} onChange={(event) => chooseAttempt(event.target.value)}>
              {courseAttempts.map((attempt) => <option key={attempt.id} value={attempt.id}>
                {attempt.quiz_title || c('attempt')} · {attempt.quiz_type === 'corrective' || attempt.is_corrective ? c('correctiveAttempt') : c('originalAttempt')} · {attempt.completed_at ? new Date(attempt.completed_at).toLocaleDateString(lang === 'ar' ? 'ar' : lang === 'fr' ? 'fr-FR' : 'en') : ''} · {attempt.correct}/{attempt.total} · {attempt.wrong_count} {c('mistakes')}
              </option>)}
            </select></div>
        </div>
        <div className="mistake-summary" aria-label={c('score')}>
          <div className="mistake-donut-tile"><span className="mistake-donut" aria-hidden="true" style={{ background: (() => { const total = Math.max(1, data.wrong_count || 0); const corr = ((data.corrected_count ?? 0) / total) * 360; const prog = ((data.in_progress_count ?? 0) / total) * 360; return `conic-gradient(#22c55e 0 ${corr}deg, #eab308 ${corr}deg ${corr + prog}deg, #ef4444 ${corr + prog}deg 360deg)` })() }}><span>{data.wrong_count}</span></span><span>{c('mistakes')}</span></div>
          <div><strong>{selectedAttempt.correct}/{selectedAttempt.total}</strong><span>{c('score')}</span></div>
          <div><strong>{data.wrong_count}</strong><span>{c('mistakes')}</span></div>
          <div><strong>{data.corrected_count ?? 0}</strong><span>{c('corrected')}</span></div>
          <div><strong>{data.remaining_count ?? data.wrong_count}</strong><span>{c('remaining')}</span></div>
          <div><strong>{data.diagnosed_count}</strong><span>{c('diagnosed')}</span></div>
        </div>
        <div className="rail-bar mistake-score-bar" role="progressbar" aria-label={c('score')} aria-valuemin={0} aria-valuemax={selectedAttempt.total || 1} aria-valuenow={selectedAttempt.correct}>
          <span style={{ width: `${selectedAttempt.total ? Math.round((selectedAttempt.correct / selectedAttempt.total) * 100) : 0}%` }} />
        </div>
        {selectedAttempt.is_corrective && selectedAttempt.corrective_for?.attempt_id && (
          <button type="button" className="button primary small top-gap" onClick={() => load(selectedAttempt.corrective_for.attempt_id, selectedAttempt.course_id)}>
            <ArrowLeft size={16} /> {c('backToOriginal')}
          </button>
        )}
      </section>
      {data.wrong_items?.length ? <div className="mistake-list">{data.wrong_items.map((item) => {
        const diagnosis = diagnoses[item.question_index] || item.diagnosis
        const hypothesis = diagnosis?.hypothesis || diagnosis?.misconceptions?.[0]?.detail || diagnosis?.mistake?.[0]?.explanation || ''
        const quotes = diagnosis?.supporting_quotes || diagnosis?.source_quotes || (diagnosis?.misconceptions || []).map((entry) => entry.source_quote).filter(Boolean)
        const mistakeStatus = item.status || (diagnosis?.resolved ? 'corrected' : item.corrective ? 'in_progress' : 'unresolved')
        const statusLabel = mistakeStatus === 'corrected' ? c('statusCorrected') : mistakeStatus === 'in_progress' ? c('statusInProgress') : c('statusUnresolved')
        return <article className="surface inner-card mistake-card" key={item.question_index} aria-labelledby={`mistake-question-${item.question_index}`}>
          <div className="card-heading"><span className="mistake-pill">{c('question')} {item.question_index + 1}</span><span className={`mistake-pill mistake-status-${mistakeStatus}`}>{statusLabel}</span>
            <span className="muted">{c('attempt')} · {selectedAttempt.correct}/{selectedAttempt.total}</span></div>
          <h3 id={`mistake-question-${item.question_index}`}>{item.question}</h3>
          <dl className="mistake-answers">
            <div><dt>{c('yourAnswer')}</dt><dd className="mistake-wrong">{item.selected_text || `—`}</dd></div>
            <div><dt>{c('correctAnswer')}</dt><dd className="mistake-right">{item.correct_text || `—`}</dd></div>
          </dl>
          {item.explanation && <p><strong>{c('why')}:</strong> {item.explanation}</p>}
          <details className="source-ref mistake-source-ref"><summary><BookOpen size={14} /> {c('source')}</summary><blockquote>{item.source_quote || c('citationUnavailable')}</blockquote></details>
          <section className="mistake-diagnosis" aria-label={c('misconception')}>
            <h4>{c('misconception')}</h4>
            {hypothesis ? <>
              <p>{hypothesis}</p>
              {quotes.map((quote, quoteIndex) => <small key={`${quoteIndex}-${quote}`}>“{quote}”</small>)}
            </> : <>
              <p className="muted">{c('diagnosisMissingBody')}</p>
              <button type="button" className="button outline small" disabled={busy || diagnosingIndex === item.question_index}
                aria-label={`${c('diagnose')} — ${c('question')} ${item.question_index + 1}`} onClick={() => diagnose(item)}>
                <Brain size={16} /> {diagnosingIndex === item.question_index ? c('diagnosing') : c('diagnose')}
              </button>
            </>}
          </section>
          <section className="mistake-recommendations" aria-label={c('recommendations')}>
            <h4>{c('recommendations')}</h4>
            {item.recommendations?.length ? <ul>{item.recommendations.map((rec, recIndex) => <li key={`${rec.title}-${recIndex}`}>
              <strong>{rec.title || c('reviewSource')}</strong>{rec.detail ? <span> — {rec.detail}</span> : null}
              {rec.source_quote ? <small>“{rec.source_quote}”</small> : null}
            </li>)}</ul> : <p className="muted">{c('diagnosisMissing')}</p>}
          </section>
          <div className="action-row top-gap">
            <button type="button" className="button primary small" disabled={busy || practicingIndex === item.question_index}
              aria-label={`${c('practice')} — ${c('question')} ${item.question_index + 1}`} onClick={() => practice(item)}>
              <Target size={16} /> {c('practice')}
            </button>
            {onOpenCourse && <button type="button" className="button outline small" onClick={() => onOpenCourse(selectedAttempt.course_id, 2)}>{c('openCourse')}</button>}
          </div>
        </article>
      })}</div> : <section className="surface inner-card empty-state"><FileQuestion size={34} /><h2>{c('noWrongTitle')}</h2><p>{c('noWrongBody')}</p></section>}
    </>}
  </>
}

function ProgressPage({ stats, results, onNavigate, onOpenCourse, onMistakes, courses = [], lang = 'en' }) {
  const safeResults = results || []
  const mistakesByCourse = []
  for (const r of safeResults) {
    const wrong = (r.questions || []).filter((q, i) => (r.answers || [])[i] !== undefined && q.correct_index !== r.answers[i]).length
    if (wrong > 0) {
      const found = mistakesByCourse.find((m) => (r.course_id && m.courseId === r.course_id) || (!r.course_id && m.title === r.course_title))
      if (found) found.count += wrong
      else mistakesByCourse.push({ title: r.course_title || 'Course', courseId: r.course_id || '', latestAttemptId: r.id || '', count: wrong })
    }
  }
  mistakesByCourse.sort((a, b) => b.count - a.count)
  const tr = (en, fr, ar) => lang === 'ar' ? ar : lang === 'fr' ? fr : en
  const perfByCourse = []
  for (const r of safeResults) {
    const found = perfByCourse.find((m) => m.title === r.course_title)
    if (found) { found.correct += r.correct || 0; found.total += r.total || 0 }
    else perfByCourse.push({ title: r.course_title || 'Course', correct: r.correct || 0, total: r.total || 0 })
  }
  const activity = []
  for (let i = 6; i >= 0; i--) {
    const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - i)
    const count = safeResults.filter((r) => { const c = new Date(r.completed_at); return c.getFullYear() === d.getFullYear() && c.getMonth() === d.getMonth() && c.getDate() === d.getDate() }).length
    activity.push({ label: d.toLocaleDateString(undefined, { weekday: 'narrow' }), count })
  }
  const activityMax = Math.max(1, ...activity.map((a) => a.count))
  const chartResults = [...safeResults].filter((r) => (r.total || 0) > 0)
    .sort((a, b) => new Date(a.completed_at || 0) - new Date(b.completed_at || 0))
  let _cumCorrect = 0; let _cumTotal = 0
  const chartPoints = chartResults.map((r) => { _cumCorrect += r.correct || 0; _cumTotal += r.total || 0; return _cumTotal ? (_cumCorrect / _cumTotal) * 100 : 0 })
  const chartCoords = chartPoints.map((p, i) => ({
    x: chartPoints.length === 1 ? 320 : 20 + (i / (chartPoints.length - 1)) * 600,
    y: 165 - p * 1.5,
    pct: Math.round(p),
  }))
  return <><div className="page-heading"><div><span className="eyebrow">{tr('EVERY STEP COUNTS', 'CHAQUE PAS COMPTE', 'كل خطوة مهمة')}</span><h1>{tr('Your progress', 'Votre progression', 'تقدمك')}</h1>
    <p>{tr("See how far you've come. All points come from real learning activity.", 'Voyez le chemin parcouru. Tous les points proviennent d’activités réelles.', 'شاهد تقدمك. كل النقاط من نشاط تعليمي حقيقي.')}</p></div><span className="heading-icon"><Trophy size={28} /></span></div>
    <div className="stats-grid">
      <StatCard icon={Sparkles} label={tr('Total XP', 'XP total', 'مجموع النقاط')} value={stats.xp} detail={`${tr('Level', 'Niveau', 'المستوى')} ${stats.level}`} tone="violet" />
      <StatCard icon={Flame} label={tr('Learning streak', 'Série d’étude', 'سلسلة الدراسة')} value={`${stats.streak} ${tr('days', 'jours', 'أيام')}`} detail={tr('Based on days studied', 'Basé sur les jours d’étude', 'بناءً على أيام الدراسة')} tone="orange" />
      <StatCard icon={FileQuestion} label={tr('Quizzes completed', 'Quiz terminés', 'اختبارات مكتملة')} value={stats.quizzes_completed} detail={`${stats.correct_answers}/${stats.total_answers} ${tr('answers correct', 'réponses correctes', 'إجابات صحيحة')}`} tone="blue" />
      <StatCard icon={Target} label={tr('Accuracy', 'Précision', 'الدقة')} value={`${stats.accuracy}%`} detail={tr('Across all quizzes', 'Sur tous les quiz', 'عبر كل الاختبارات')} tone="green" />
    </div>
    {chartCoords.length > 0 && <section className="inner-card surface top-gap"><div className="card-heading"><div><span className="eyebrow">{tr('OVER TIME', 'AU FIL DU TEMPS', 'مع مرور الوقت')}</span><h3>{tr('Accuracy over time', 'Précision dans le temps', 'الدقة عبر الزمن')}</h3></div><Target size={21} className="muted" /></div>
      <svg className="perf-chart" viewBox="0 0 640 180" role="img" aria-label={`${tr('Cumulative quiz accuracy', 'Précision cumulée des quiz', 'الدقة التراكمية للاختبارات')}: ${chartCoords[chartCoords.length - 1].pct}%`}>
        <line x1="20" y1="165" x2="620" y2="165" stroke="#dbe3ef" strokeWidth="1.5" />
        <line x1="20" y1="90" x2="620" y2="90" stroke="#e8eef8" strokeWidth="1" />
        <line x1="20" y1="15" x2="620" y2="15" stroke="#e8eef8" strokeWidth="1" />
        {chartCoords.length > 1 && <polyline points={chartCoords.map((p) => `${p.x},${p.y}`).join(' ')} fill="none" stroke="#2f7bff" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />}
        {chartCoords.map((p, i) => <circle key={i} cx={p.x} cy={p.y} r="4.5" fill="#22d3ee" stroke="#fff" strokeWidth="1.5" />)}
      </svg>
      <p className="muted">{tr('Cumulative accuracy across your completed quizzes, oldest to newest.', 'Précision cumulée de vos quiz terminés, du plus ancien au plus récent.', 'الدقة التراكمية عبر اختباراتك المنجزة، من الأقدم إلى الأحدث.')}</p></section>}
    <section className="inner-card surface top-gap"><div className="card-heading"><div><span className="eyebrow">{tr('LEVEL UP', 'MONTER DE NIVEAU', 'ارتقِ')}</span><h3>{tr('Level', 'Niveau', 'المستوى')} {stats.level}</h3></div><span className="level-pill">{stats.xp % 100}/100 XP</span></div>
      <div className="progress-track" role="progressbar" aria-label={tr('Progress to next level', 'Progression vers le niveau suivant', 'التقدم نحو المستوى التالي')} aria-valuenow={stats.xp % 100} aria-valuemin={0} aria-valuemax={100}>
        <div style={{ width: `${stats.xp % 100}%` }} /></div><p className="muted">{stats.next_level_xp} XP {tr('until level', 'avant le niveau', 'حتى المستوى')} {stats.level + 1}</p></section>
    <div className="dashboard-columns top-gap">
      <section className="inner-card surface"><div className="card-heading"><div><span className="eyebrow">{tr('SUBJECT PERFORMANCE', 'RÉSULTATS PAR COURS', 'الأداء حسب المقرر')}</span><h3>{tr('Your average score by course', 'Votre moyenne par cours', 'متوسط درجاتك حسب المقرر')}</h3></div><Target size={21} className="muted" /></div>
        {perfByCourse.length ? <div className="perf-list">{perfByCourse.map((p) => { const pct = p.total ? Math.round((p.correct / p.total) * 100) : 0; return <div key={p.title} className="perf-row">
          <span className="perf-icon"><BookOpen size={17} /></span>
          <span className="perf-main"><span className="perf-head"><strong>{p.title}</strong><span>{pct}%</span></span>
          <span className="rail-bar" role="progressbar" aria-label={`${p.title} accuracy`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}><span style={{ width: `${pct}%` }} /></span></span></div> })}</div>
          : <p className="muted top-gap">{tr('Complete a quiz and your subject performance will appear here.', 'Terminez un quiz et vos résultats par cours apparaîtront ici.', 'أكمل اختباراً وستظهر نتائجك حسب المقرر هنا.')}</p>}</section>
      <section className="inner-card surface"><div className="card-heading"><div><span className="eyebrow">{tr('LEARNING ACTIVITY', 'ACTIVITÉ D’APPRENTISSAGE', 'نشاط التعلم')}</span><h3>{tr('Quizzes completed — last 7 days', 'Quiz terminés — 7 derniers jours', 'اختبارات منجزة — آخر 7 أيام')}</h3></div><Clock3 size={21} className="muted" /></div>
        <div className="activity-chart" role="img" aria-label={`Quiz activity in the last 7 days: ${activity.map((a) => a.count).join(', ')}`}>
          {activity.map((a, i) => <div key={i} className="activity-col"><span className="activity-bar" style={{ height: `${a.count ? Math.max(12, Math.round((a.count / activityMax) * 100)) : 4}%` }} /><small>{a.label}</small><strong>{a.count}</strong></div>)}
        </div></section>
    </div>
    <div className="dashboard-columns top-gap">
      <section className="inner-card surface"><div className="card-heading"><div><span className="eyebrow">{tr('MISTAKE PATTERNS', 'TENDANCES D’ERREURS', 'أنماط الأخطاء')}</span><h3>{tr('Most common areas to improve', 'Points à améliorer', 'أهم نقاط للتحسين')}</h3></div><FileQuestion size={21} className="muted" /></div>
        {mistakesByCourse.length ? <div className="history-list">{mistakesByCourse.slice(0, 5).map((m) => <div key={m.courseId || m.title}>
          <span><strong>{m.title}</strong><small>{tr('Incorrect answers recorded', 'Réponses incorrectes enregistrées', 'إجابات خاطئة مسجلة')}</small></span><span className="mistake-pill">{m.count} {m.count === 1 ? tr('mistake', 'erreur', 'خطأ') : tr('mistakes', 'erreurs', 'أخطاء')}</span>
          <button type="button" className="button outline small" onClick={() => onMistakes ? onMistakes(m.courseId, m.latestAttemptId) : onNavigate?.('mistakes')}>{tr('Review', 'Revoir', 'مراجعة')}</button></div>)}</div>
          : <p className="muted top-gap">{tr('No mistakes recorded yet. Complete a quiz and your patterns will appear here.', 'Aucune erreur enregistrée pour le moment. Terminez un quiz et vos tendances apparaîtront ici.', 'لا أخطاء مسجلة بعد. أكمل اختباراً وستظهر أنماطك هنا.')}</p>}
        <button className="link-arrow lower-link" onClick={() => onMistakes ? onMistakes(mistakesByCourse[0]?.courseId || '', mistakesByCourse[0]?.latestAttemptId || '') : onNavigate?.('mistakes')}>{tr('Review mistakes in a course', 'Revoir les erreurs d’un cours', 'راجع أخطاء مقرر')} <ArrowRight size={15} /></button></section>
      <section className="inner-card surface"><div className="card-heading"><div><span className="eyebrow">{tr('KNOWLEDGE DNA', 'ADN DES CONNAISSANCES', 'خريطة المعرفة')}</span><h3>{tr('Your understanding', 'Votre compréhension', 'فهمك')}</h3></div><Brain size={21} className="muted" /></div>
        <p className="muted">{tr('Open Knowledge DNA inside a course to map its concepts, prerequisites, and evidence-based mastery. Mastery is never guessed — it comes from your graded answers.', 'Ouvrez l’ADN des connaissances dans un cours pour cartographier concepts, prérequis et maîtrise fondée sur des preuves. La maîtrise n’est jamais devinée — elle vient de vos réponses corrigées.', 'افتح خريطة المعرفة داخل مقرر لرسم مفاهيمه ومتطلباته وإتقانه القائم على الأدلة. لا يُخمن الإتقان أبداً — بل يأتي من إجاباتك المصححة.')}</p>
        <button className="button outline small" onClick={() => {
          const dnaCourse = courses.find((course) => course.id === mistakesByCourse[0]?.courseId) || courses[0]
          if (dnaCourse && onOpenCourse) onOpenCourse(dnaCourse.id, 4)
          else onNavigate?.('courses')
        }}><Brain size={16} /> {tr('Open Knowledge DNA', 'Ouvrir la carte des connaissances', 'افتح خريطة المعرفة')}</button></section>
    </div>
    <div className="dashboard-columns top-gap">
      <section className="inner-card surface"><span className="eyebrow">{tr('EARNED, NOT GIVEN', 'MÉRITÉS, PAS DONNÉS', 'مكتسبة لا ممنوحة')}</span><h3>{tr('Achievement badges', 'Badges de réussite', 'شارات الإنجاز')}</h3>
        {stats.badges?.length ? <div className="badge-list">{stats.badges.map((badge) => <div key={badge.id} className="badge-row">
          <span className="badge-icon"><Award size={20} /></span><span><strong>{badge.label}</strong><small>{badge.description}</small></span></div>)}</div>
          : <p className="muted top-gap">{tr('Analyze a course or complete a quiz to start collecting badges.', 'Analysez un cours ou terminez un quiz pour commencer à collecter des badges.', 'حلّل مقرراً أو أكمل اختباراً لبدء جمع الشارات.')}</p>}</section>
      <section className="inner-card surface"><span className="eyebrow">{tr('KEEP BUILDING', 'CONTINUEZ', 'واصل البناء')}</span><h3>{tr('Quiz history', 'Historique des quiz', 'سجل الاختبارات')}</h3>
        {safeResults.length ? <div className="history-list">{safeResults.map((result) => <div key={result.id}>
          <span><strong>{result.course_title}</strong><small>{new Date(result.completed_at).toLocaleDateString()}</small></span>
          <strong>{result.correct}/{result.total}</strong></div>)}</div> : <p className="muted top-gap">{tr('Your completed quizzes will appear here.', 'Vos quiz terminés apparaîtront ici.', 'ستظهر اختباراتك المكتملة هنا.')}</p>}</section>
    </div>
  </>
}

function PlanPage({ courses, profile, results, run, busy, initialMode = 'regular', mode: modeProp, onModeChange }) {
  const [selected, setSelected] = useState(courses[0]?.id || '')
  const [plan, setPlan] = useState(null)
  const [weaknesses, setWeaknesses] = useState(null)
  const [recommendations, setRecommendations] = useState(null)
  const [internalMode, setInternalMode] = useState(initialMode === 'exam_rescue' ? 'exam_rescue' : 'regular')
  const mode = modeProp || internalMode
  const setMode = (next) => { setInternalMode(next); onModeChange?.(next) }
  const [examAt, setExamAt] = useState('')
  const [timezone, setTimezone] = useState('UTC')
  const [availableMinutes, setAvailableMinutes] = useState(profile.study_minutes || 60)
  const [examPlan, setExamPlan] = useState(null)
  const [doneTasks, setDoneTasks] = useState([])
  const lang = profile?.language || 'en'
  const tr3 = (en, fr, ar) => (lang === 'fr' ? fr : lang === 'ar' ? ar : en)
  useEffect(() => {
    if (!selected) return undefined
    let active = true
    const loaders = [
      ['recommendations', setRecommendations],
      ['weaknesses', setWeaknesses],
      ['study_plan', setPlan],
    ]
    loaders.forEach(([kind, setter]) => {
      api(`/recommendations/?course_id=${selected}&language=${lang}&kind=${kind}`)
        .then((data) => { if (active && data?.items?.length) setter(data.items) })
        .catch(() => {})
    })
    return () => { active = false }
  }, [selected, lang])
  const [pendingKinds, setPendingKinds] = useState({})
  const study = async (path, setter, extra = {}) => {
    if (pendingKinds[path]) return
    setPendingKinds((prev) => ({ ...prev, [path]: true }))
    const history = results.filter((r) => courses.find((c) => c.id === selected)?.quizzes.some((q) => q.id === r.quiz_id))
    const details = `Student goal: ${profile.goals}. Available study time: ${profile.study_minutes} minutes/day. Quiz results: ${
      JSON.stringify(history.map((r) => ({ correct: r.correct, total: r.total, wrong_questions: r.questions.filter(
        (question, index) => question.correct_index !== r.answers[index]).map((q) => q.question),
      }))).slice(0, 1800) || 'None yet'}.`
    try {
      const data = await run(path, { course_id: selected, details, ...extra })
      if (data) setter(data.items)
    } finally {
      setPendingKinds((prev) => ({ ...prev, [path]: false }))
    }
  }
  const createExamRescue = async () => {
    const history = results.filter((r) => courses.find((c) => c.id === selected)?.quizzes.some((q) => q.id === r.quiz_id))
    const evidence = history.length ? JSON.stringify(history.slice(-3).map((r) => ({ correct: r.correct, total: r.total, wrong_questions: (r.questions || []).filter((q, i) => q.correct_index !== (r.answers || [])[i]).map((q) => q.question) }))).slice(0, 1800) : 'No quiz results yet'
    const data = await run('/exam-rescue/', { course_id: selected, details: `Exam date: ${examAt}. Time zone: ${timezone}. Available minutes: ${availableMinutes}. Goal: ${profile.goals || ''}. Recent quiz evidence (prioritize these weak concepts first): ${evidence}` })
    if (data) { setExamPlan(data); setDoneTasks([]) }
  }
  return <><div className="page-heading"><div><span className="eyebrow">{tr3('MADE FOR YOUR JOURNEY', 'PENSÉ POUR VOTRE PARCOURS', 'مصمم لرحلتك')}</span><h1>{tr3('Your study plan', 'Votre plan d’étude', 'خطة دراستك')}</h1>
    <p>{tr3('A little more direction, a lot more confidence.', 'Un peu plus de direction, beaucoup plus de confiance.', 'اتجاه أوضح وثقة أكبر.')}</p></div><span className="heading-icon"><Target size={28} /></span></div>
    <div className="inner-card surface"><div className="card-heading"><div><span className="eyebrow">{tr3('PERSONALIZED TO YOU', 'PERSONNALISÉ POUR VOUS', 'مخصص لك')}</span><h3>{tr3('Build your next steps', 'Préparez vos prochaines étapes', 'ابنِ خطواتك التالية')}</h3></div></div>
      <div className="segmented top-gap" aria-label={tr3('Plan mode', 'Mode de plan', 'وضع الخطة')}>
        <button type="button" className={mode === 'regular' ? 'selected' : ''} aria-pressed={mode === 'regular'} onClick={() => setMode('regular')}>{tr3('Regular Study Plan', 'Plan d’étude régulier', 'خطة دراسة عادية')}</button>
        <button type="button" className={mode === 'exam_rescue' ? 'selected' : ''} aria-pressed={mode === 'exam_rescue'} onClick={() => setMode('exam_rescue')}>{tr3('Exam Rescue', 'Exam Rescue', 'إنقاذ الامتحان')}</button>
      </div>
      <p className="muted">{tr3('Based on your course, goals and quiz results — not generic advice.', 'Basé sur votre cours, vos objectifs et vos résultats — pas des conseils génériques.', 'مبني على مقررك وأهدافك ونتائج اختباراتك — ليس نصائح عامة.')}</p>
      <label htmlFor="plan-course">{tr3('Choose a course', 'Choisir un cours', 'اختر مقرراً')}</label>
      <select id="plan-course" value={selected} onChange={(e) => { setSelected(e.target.value); setPlan(null); setWeaknesses(null); setRecommendations(null) }}>
        {courses.map((course) => <option key={course.id} value={course.id}>{course.title}</option>)}</select>
      {courses.length ? <div className="action-row">
        <button className="button primary" disabled={!!pendingKinds['/study-plan/']} onClick={() => study('/study-plan/', setPlan, { regenerate: true })}><Target size={17} /> {tr3('Create study plan', 'Créer le plan d’étude', 'أنشئ خطة الدراسة')}</button>
        <button className="button outline" disabled={!!pendingKinds['/weaknesses/']} onClick={() => study('/weaknesses/', setWeaknesses, { regenerate: true })}>{tr3('Analyze weaknesses', 'Analyser les points faibles', 'حلّل نقاط الضعف')}</button>
        <button className="button outline" disabled={!!pendingKinds['/recommendations/']} onClick={() => study('/recommendations/', setRecommendations, { regenerate: true })}>{tr3('Get recommendations', 'Obtenir des recommandations', 'احصل على توصيات')}</button>
      </div> : <p className="muted top-gap">{tr3('Add a course to start planning your learning.', 'Ajoutez un cours pour commencer à planifier.', 'أضف مقرراً للبدء في التخطيط.')}</p>}
      {mode === 'exam_rescue' && courses.length > 0 && <div className="top-gap stack">
        <label htmlFor="exam-at">{tr3('Exam date and time', 'Date et heure de l’examen', 'تاريخ ووقت الامتحان')}</label>
        <input id="exam-at" type="datetime-local" value={examAt} onChange={(e) => setExamAt(e.target.value)} />
        <label htmlFor="exam-timezone">{tr3('Time zone', 'Fuseau horaire', 'المنطقة الزمنية')}</label>
        <select id="exam-timezone" value={timezone} onChange={(e) => setTimezone(e.target.value)}>
          <option value="UTC">UTC</option><option value="en">{tr3('English locale', 'Anglais (local)', 'الإنجليزية (محلية)')}</option><option value="fr">{tr3('French locale', 'Français (local)', 'الفرنسية (محلية)')}</option><option value="ar">{tr3('Arabic locale', 'Arabe (local)', 'العربية (محلية)')}</option>
        </select>
        <label htmlFor="exam-minutes">{tr3('Available study time (minutes)', 'Temps d’étude disponible (minutes)', 'وقت الدراسة المتاح (دقائق)')}</label>
        <input id="exam-minutes" type="number" min="15" max="1440" value={availableMinutes} onChange={(e) => setAvailableMinutes(Number(e.target.value))} />
        <button className="button primary" type="button" onClick={createExamRescue} disabled={busy || !examAt}><Target size={17} /> {tr3('Create Exam Rescue plan', 'Créer le plan Exam Rescue', 'أنشئ خطة إنقاذ الامتحان')}</button>
      </div>}
    </div>
    {[[tr3('Your plan', 'Votre plan', 'خطتك'), plan], [tr3('Areas to revisit', 'Points à retravailler', 'نقاط يجب مراجعتها'), weaknesses], [tr3('Recommended next steps', 'Prochaines étapes recommandées', 'الخطوات التالية الموصى بها'), recommendations]].map(([heading, items]) =>
      items && <section key={heading} className="inner-card surface top-gap"><span className="eyebrow">{tr3('GROUNDED IN YOUR COURSE', 'FONDÉ SUR VOTRE COURS', 'مستند إلى مقررك')}</span><h3>{heading}</h3>
        <div className="plan-list">{items.map((item, index) => <article key={index}><span>{String(index + 1).padStart(2, '0')}</span>
          <div><h4>{item.title}</h4><p>{item.detail}</p><SourceReferences sourceQuote={item.source_quote} courseTitle={courses.find((course) => course.id === selected)?.title} lang={lang} /></div></article>)}</div></section>)}
    {examPlan && <section className="inner-card surface top-gap"><span className="eyebrow">{tr3('EXAM RESCUE', 'EXAM RESCUE', 'إنقاذ الامتحان')}</span><h3>{tr3('Exam Rescue plan', 'Plan Exam Rescue', 'خطة إنقاذ الامتحان')}</h3>
      <p className="muted">{tr3('Exam', 'Examen', 'الامتحان')}: {examPlan.exam_at || examAt} · {tr3('Time zone', 'Fuseau horaire', 'المنطقة الزمنية')}: {examPlan.timezone || timezone} · {tr3('Available', 'Disponible', 'المتاح')}: {examPlan.available_minutes || availableMinutes} min</p>
      <p className="muted">{tr3(`${doneTasks.length} of ${(examPlan.tasks || examPlan.plan || []).length} tasks completed. After new quiz results, create the plan again to adapt it to your latest evidence.`, `${doneTasks.length} tâche(s) terminée(s) sur ${(examPlan.tasks || examPlan.plan || []).length}. Après de nouveaux résultats de quiz, recréez le plan pour l’adapter à vos dernières preuves.`, `اكتملت ${doneTasks.length} من ${(examPlan.tasks || examPlan.plan || []).length} مهام. بعد نتائج اختبار جديدة، أنشئ الخطة مجدداً لتكييفها مع أحدث أدلتك.`)}</p>
      <div className="rail-bar" role="progressbar" aria-label={tr3('Exam Rescue progress', 'Progression Exam Rescue', 'تقدم إنقاذ الامتحان')} aria-valuemin={0} aria-valuemax={(examPlan.tasks || examPlan.plan || []).length || 1} aria-valuenow={doneTasks.length}><span style={{ width: `${(examPlan.tasks || examPlan.plan || []).length ? Math.round((doneTasks.length / (examPlan.tasks || examPlan.plan || []).length) * 100) : 0}%` }} /></div>
      <div className="plan-list">{(examPlan.tasks || examPlan.plan || []).map((item, index) => <article key={index} className={doneTasks.includes(index) ? 'task-done' : ''}><span>{String(index + 1).padStart(2, '0')}</span>
        <div><h4>{item.title || item.task_type || 'Task'}</h4><p>{item.detail || tr3(`Type: ${item.task_type || 'review'} · ${item.duration_minutes || 0} minutes`, `Type : ${item.task_type || 'révision'} · ${item.duration_minutes || 0} minutes`, `النوع: ${item.task_type || 'مراجعة'} · ${item.duration_minutes || 0} دقائق`)}</p>{item.source_quote && <SourceReferences sourceQuote={item.source_quote} lang={lang} />}</div>
        <label className="exam-task-check"><input type="checkbox" checked={doneTasks.includes(index)} onChange={(e) => setDoneTasks((old) => e.target.checked ? [...old, index] : old.filter((i) => i !== index))} /> {tr3('Done', 'Terminé', 'تم')}</label></article>)}</div></section>}
  </>
}

function ExportPage({ courses, exportPdf, busy, user, notify, focusOffline = false }) {
  const [selected, setSelected] = useState(courses[0]?.id || '')
  const [offlineStatus, setOfflineStatus] = useState('')
  const [passphrase, setPassphrase] = useState('')
  const [unlocked, setUnlocked] = useState(false)
  const accountKey = `studypilot.offline.${user?.username || 'anon'}`
  const lang = user?.language || 'en'
  const tr3 = (en, fr, ar) => (lang === 'fr' ? fr : lang === 'ar' ? ar : en)
  const reports = [
    { type: 'summary', name: tr3('Course summary', 'Résumé du cours', 'ملخص المقرر'), description: tr3('A clear overview and key concepts.', 'Un aperçu clair et les concepts clés.', 'نظرة عامة واضحة والمفاهيم الأساسية.'), icon: FileText, course: true },
    { type: 'notes', name: tr3('Revision notes', 'Notes de révision', 'ملاحظات المراجعة'), description: tr3('Your take-anywhere study companion.', 'Votre compagnon de révision partout.', 'رفيق مراجعتك أينما كنت.'), icon: BookOpen, course: true },
    { type: 'quiz', name: tr3('Generated quizzes', 'Quiz générés', 'اختبارات مُنشأة'), description: tr3('Questions, answers and explanations.', 'Questions, réponses et explications.', 'أسئلة وإجابات وشروحات.'), icon: FileQuestion, course: true },
    { type: 'results', name: tr3('Quiz results', 'Résultats de quiz', 'نتائج الاختبارات'), description: tr3('Your quiz history and answer breakdown.', 'Votre historique et le détail de vos réponses.', 'سجل اختباراتك وتفصيل إجاباتك.'), icon: Target },
    { type: 'analytics', name: tr3('Learning analytics', 'Analyses d’apprentissage', 'تحليلات التعلم'), description: tr3('Progress, XP, streaks and badges.', 'Progression, XP, séries et badges.', 'التقدم والنقاط والسلسلة والشارات.'), icon: Trophy },
  ]
  const ensureUnlocked = async () => {
    if (!passphrase || passphrase.length < 8) throw new Error('Enter a passphrase (8+ chars) to protect offline data.')
    const configured = await hasEncryptedPack(accountKey)
    if (configured) await unlockPack(accountKey, passphrase)
    else await setupPackEncryption(accountKey, passphrase)
    setUnlocked(true)
  }
  const saveOfflinePack = async () => {
    const course = courses.find((c) => c.id === selected)
    if (!course) return
    let serverPack = null
    try {
      serverPack = await api('/offline-study-pack/', { method: 'POST', body: { course_id: course.id, details: 'Save offline study pack for selected course materials.' } })
    } catch (e) {
      serverPack = { local_only: true, error: e.message }
    }
    // Save minimal metadata for UI/listing (no private content).
    const metadata = { courses: { [course.id]: { id: course.id, title: course.title, saved_at: new Date().toISOString() } }, pack_id: serverPack?.pack_id || null, saved_at: new Date().toISOString() }
    localStorage.setItem(accountKey, JSON.stringify(metadata))
    // Save encrypted private content only when unlocked.
    let encryptedSaved = false
    try {
      if (!unlocked) {
        // try setup/unlock only if passphrase was provided; otherwise keep metadata-only save
        if (passphrase && passphrase.length >= 8) await ensureUnlocked()
      }
      if (unlocked || (passphrase && passphrase.length >= 8)) {
        const fullPack = { accountKey, pack_id: serverPack?.pack_id || null, course: { id: course.id, title: course.title, analysis: course.analysis, quizzes: course.quizzes || [] }, serverPack, saved_at: new Date().toISOString() }
        await saveOfflinePackDb(accountKey, { ...fullPack, key: accountKey })
        encryptedSaved = true
      }
    } catch (e) {
      setOfflineStatus(tr3(`Offline pack saved for "${course.title}" (metadata). Encrypted private content not saved: ${e.message}`, `Pack hors ligne enregistré pour « ${course.title} » (métadonnées). Contenu privé chiffré non enregistré : ${e.message}`, `تم حفظ حزمة دون اتصال لـ "${course.title}" (بيانات وصفية). لم يُحفظ المحتوى الخاص المشفر: ${e.message}`))

      return
    }
    setOfflineStatus(tr3(`Offline pack saved for "${course.title}". ${encryptedSaved ? 'Private content encrypted on this device.' : 'Set a passphrase to encrypt private content.'} ${serverPack?.pack_id ? 'Server pack registered for sync.' : 'Connect to register for sync.'}`, `Pack hors ligne enregistré pour « ${course.title} ». ${encryptedSaved ? 'Contenu privé chiffré sur cet appareil.' : 'Définissez une phrase de passe pour chiffrer le contenu privé.'} ${serverPack?.pack_id ? 'Pack serveur enregistré pour la synchronisation.' : 'Connectez-vous pour enregistrer la synchronisation.'}`, `تم حفظ حزمة دون اتصال لـ "${course.title}". ${encryptedSaved ? 'المحتوى الخاص مشفر على هذا الجهاز.' : 'عيّن عبارة مرور لتشفير المحتوى الخاص.'} ${serverPack?.pack_id ? 'تم تسجيل الحزمة على الخادم للمزامنة.' : 'اتصل لتسجيل المزامنة.'}`))

  }
  const clearOfflinePack = async () => {
    try {
      const pending = await countPendingAttempts(accountKey)
      if (pending > 0) {
        const ok = window.confirm(`You have ${pending} pending offline attempt(s) not synced. Removing the offline pack will delete them. Cancel to keep them.`)
        if (!ok) return
      }
    } catch {}
    localStorage.removeItem(accountKey)
    try { await clearAccountOfflineData(accountKey) } catch {}
    lockPack(accountKey); setUnlocked(false); setOfflinePackData(null)
    setOfflineStatus(tr3('Offline study pack removed from this device.', 'Pack d’étude hors ligne supprimé de cet appareil.', 'تمت إزالة حزمة الدراسة دون اتصال من هذا الجهاز.'))

  }
  const [offlinePackData, setOfflinePackData] = useState(null)
  const [offlineQuiz, setOfflineQuiz] = useState(null)
  const [offlineAnswers, setOfflineAnswers] = useState({})
  const [pendingCount, setPendingCount] = useState(0)
  const [storageInfo, setStorageInfo] = useState('')
  const offlineHeadingRef = useRef(null)
  useEffect(() => { navigator.storage?.estimate?.().then((e) => { if (e?.usage != null) setStorageInfo(`≈${(e.usage / 1048576).toFixed(1)} MB ${uiText(user?.language || 'en').savedOnDevice}.`) }).catch(() => {}) }, [])
  useEffect(() => {
    if (focusOffline) offlineHeadingRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  }, [focusOffline])
  const refreshPendingCount = async () => { try { setPendingCount(await countPendingAttempts(accountKey)) } catch { setPendingCount(0) } }
  const loadOfflinePack = async () => {
    try {
      if (!unlocked) await ensureUnlocked()
      const pack = await getOfflinePackDb(accountKey)
      if (!pack || pack.locked) { setOfflineStatus(pack?.legacy ? tr3('Legacy unencrypted pack found. Remove it and save a new encrypted pack.', 'Ancien pack non chiffré trouvé. Supprimez-le et enregistrez un nouveau pack chiffré.', 'وُجدت حزمة قديمة غير مشفرة. أزلها واحفظ حزمة مشفرة جديدة.') : tr3('Offline pack is locked.', 'Le pack hors ligne est verrouillé.', 'حزمة دون اتصال مقفلة.')); return }
      setOfflinePackData(pack)
      await refreshPendingCount()
      setOfflineStatus(tr3('Offline pack loaded.', 'Pack hors ligne chargé.', 'تم تحميل الحزمة دون اتصال.'))
    } catch (e) {
      setOfflineStatus(e.message || tr3('Could not load offline pack.', 'Impossible de charger le pack hors ligne.', 'تعذر تحميل الحزمة دون اتصال.'))
    }
  }
  const saveOfflineAttempt = async () => {
    if (!offlineQuiz) return
    const ordered = offlineQuiz.questions.map((_, i) => offlineAnswers[i])
    if (ordered.some((a) => a === undefined)) { setOfflineStatus(tr3('Answer all questions before saving.', 'Répondez à toutes les questions avant d’enregistrer.', 'أجب عن جميع الأسئلة قبل الحفظ.')); return }
    try {
      const clientAttemptId = crypto?.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`
      let payloadHash = ''
      try {
        const msg = new TextEncoder().encode(JSON.stringify({answers: ordered, quiz_id: offlineQuiz.id}))
        const buf = await crypto.subtle.digest('SHA-256', msg)
        payloadHash = Array.from(new Uint8Array(buf)).map(b=>b.toString(16).padStart(2,'0')).join('')
      } catch {}
      await queueAttempt(accountKey, { client_attempt_id: clientAttemptId, quiz_id: offlineQuiz.id, answers: ordered, payload_hash: payloadHash })
      setOfflineQuiz(null); setOfflineAnswers({})
      await refreshPendingCount()
      setOfflineStatus('Offline attempt saved (encrypted). It will sync when you reconnect.')

    } catch (e) {
      setOfflineStatus(e.message || tr3('Could not save offline attempt.', 'Impossible d’enregistrer la tentative hors ligne.', 'تعذر حفظ المحاولة دون اتصال.'))
    }
  }
  return <><div className="course-band"><div className="page-heading course-band-head"><div><span className="eyebrow">{tr3('YOUR WORK, YOUR WAY', 'VOTRE TRAVAIL, VOTRE FAÇON', 'عملك بأسلوبك')}</span><h1>{tr3('Export center', 'Centre d’export', 'مركز التصدير')}</h1>
    <p>{tr3('Beautifully formatted PDF reports, ready to download and keep.', 'Des rapports PDF bien présentés, prêts à télécharger et conserver.', 'تقارير PDF منسقة بعناية، جاهزة للتنزيل والحفظ.')}</p></div><span className="heading-icon"><Download size={28} /></span></div></div>
    <div className="surface inner-card"><label htmlFor="export-course">{tr3('Choose a course for course-based reports', 'Choisir un cours pour les rapports par cours', 'اختر مقرراً للتقارير حسب المقرر')}</label>
      <select id="export-course" value={selected} onChange={(e) => setSelected(e.target.value)}>
        {courses.length ? courses.map((course) => <option key={course.id} value={course.id}>{course.title}</option>)
          : <option value="">{tr3('No courses yet', 'Aucun cours pour le moment', 'لا مقررات بعد')}</option>}</select></div>
    <div className="export-grid">{reports.map(({ type, name, description, icon: Icon, course }) =>
      <article className="export-card" key={type}><span className="export-icon"><Icon size={23} /></span>
        <div><h3>{name}</h3><p>{description}</p></div><button className="button outline small" disabled={course && !selected} onClick={() => exportPdf(type, course ? selected : undefined)}>
          <Download size={16} /> {tr3('Download PDF', 'Télécharger le PDF', 'تنزيل PDF')}</button></article>)}</div>
    <section className="surface inner-card top-gap">
      <div className="card-heading"><div><span className="eyebrow">{tr3('OFFLINE STUDY PACK', 'PACK HORS LIGNE', 'حزمة الدراسة دون اتصال')}</span><h3 ref={offlineHeadingRef} tabIndex={-1}>{tr3('Available offline', 'Disponible hors ligne', 'متاح دون اتصال')}</h3></div></div>
      {storageInfo && <p className="muted">{tr3('Local storage:', 'Stockage local :', 'التخزين المحلي:')} {storageInfo}</p>}
      <p className="muted">{tr3('Save selected course materials on this device for offline review. Private materials are encrypted in IndexedDB with a passphrase (AES-GCM). Quizzes and AI features require reconnection for server grading/generation.', 'Enregistrez les supports sélectionnés sur cet appareil pour réviser hors ligne. Les contenus privés sont chiffrés (AES-GCM) avec une phrase secrète. Les quiz et l’IA requièrent une reconnexion.', 'احفظ مواد المقرر المختارة على هذا الجهاز للمراجعة دون اتصال. المحتويات الخاصة مشفرة بمفتاح سري. الاختبارات والذكاء الاصطناعي يتطلبان الاتصال.')}</p>
      <label className="field">{tr3('Offline passphrase', 'Phrase secrète hors ligne', 'عبارة سرية دون اتصال')}
        <input type="password" value={passphrase} onChange={(e) => setPassphrase(e.target.value)} placeholder={tr3('Enter passphrase (8+ characters)', 'Entrez une phrase secrète (8+ caractères)', 'أدخل عبارة سرية (8+ أحرف)')} autoComplete="new-password" />
      </label>
      <div className="action-row">
        <button className="button outline" type="button" onClick={async () => { try { await ensureUnlocked(); setOfflineStatus('Offline pack unlocked for this session.'); } catch (e) { setOfflineStatus(e.message) } }}>{tr3('Unlock / Set passphrase', 'Déverrouiller / Définir la phrase secrète', 'فتح / تعيين العبارة السرية')}</button>
        <button className="button primary" type="button" onClick={saveOfflinePack} disabled={!selected}><Download size={16} /> {tr3('Save offline pack', 'Enregistrer le pack hors ligne', 'احفظ الحزمة دون اتصال')}</button>
        <button className="button outline" type="button" onClick={loadOfflinePack}>{tr3('View offline pack', 'Voir le pack hors ligne', 'اعرض الحزمة دون اتصال')}</button>
        <button className="button outline" type="button" onClick={clearOfflinePack}>{tr3('Remove offline pack', 'Supprimer le pack hors ligne', 'احذف الحزمة دون اتصال')}</button>
        <button className="button outline" type="button" onClick={() => { lockPack(accountKey); setUnlocked(false); setOfflinePackData(null); setOfflineStatus('Offline pack locked.'); }}>{tr3('Lock', 'Verrouiller', 'قفل')}</button>
      </div>
      {offlineStatus && <p className="muted top-gap" role="status">{studentText(offlineStatus, user?.language || 'en')}</p>}
      {offlinePackData?.course && <div className="inner-card top-gap">
        <h4>Downloaded: {offlinePackData.course.title}</h4>
        <p className="muted">Saved: {offlinePackData.saved_at ? new Date(offlinePackData.saved_at).toLocaleString() : 'Unknown'} · Pending attempts: {pendingCount}</p>
        {offlinePackData.course.analysis?.summary && <p><strong>Summary:</strong> {offlinePackData.course.analysis.summary}</p>}
        {offlinePackData.course.analysis?.revision_notes?.length > 0 && <div><strong>{tr3('Revision notes', 'Notes de révision', 'ملاحظات المراجعة')}</strong><ul>{offlinePackData.course.analysis.revision_notes.map((n,i)=><li key={i}><strong>{n.title}:</strong> {n.detail}</li>)}</ul></div>}
        {offlinePackData.course.analysis?.key_definitions?.length > 0 && <div><strong>{tr3('Key definitions', 'Définitions clés', 'التعريفات الأساسية')}</strong><ul>{offlinePackData.course.analysis.key_definitions.map((d,i)=><li key={i}><strong>{d.term}:</strong> {d.definition}</li>)}</ul></div>}
        {offlinePackData.course.analysis?.concepts?.length > 0 && <div><strong>{tr3('Knowledge DNA concepts', 'Concepts ADN des connaissances', 'مفاهيم خريطة المعرفة')}</strong><ul>{offlinePackData.course.analysis.concepts.map((c,i)=><li key={i}><strong>{c.title}:</strong> {c.detail}</li>)}</ul></div>}
        {offlinePackData.course.quizzes?.length > 0 && <div className="top-gap">
          <strong>{tr3('Offline quizzes', 'Quiz hors ligne', 'اختبارات دون اتصال')}</strong>
          <div className="action-row">{offlinePackData.course.quizzes.map((q, idx) => <button key={q.id || idx} type="button" className="button outline small" onClick={() => { setOfflineQuiz(q); setOfflineAnswers({}); }}>Practice quiz {idx + 1}</button>)}</div>
        </div>}
        {offlineQuiz && <div className="inner-card top-gap">
          <h4>{tr3('Offline practice (will sync for server grading)', 'Exercice hors ligne (synchronisation pour correction serveur)', 'تدريب دون اتصال (سيُزامَن للتصحيح على الخادم)')}</h4>
          {offlineQuiz.questions?.map((q, i) => <fieldset key={i} className="question"><legend>{q.question}</legend>
            <div className="options">{(q.options || []).map((opt, oi) => <label key={oi} className={`option ${offlineAnswers[i] === oi ? 'chosen' : ''}`}>
              <input type="radio" name={`offline-q-${i}`} checked={offlineAnswers[i] === oi} onChange={() => setOfflineAnswers((a) => ({ ...a, [i]: oi }))} />
              <span className="option-letter">{String.fromCharCode(65 + oi)}</span>{opt}</label>)}</div>
          </fieldset>)}
          <div className="action-row">
            <button type="button" className="button primary" onClick={saveOfflineAttempt}>{tr3('Save offline answers', 'Enregistrer les réponses hors ligne', 'حفظ الإجابات دون اتصال')}</button>
            <button type="button" className="button outline" onClick={() => { setOfflineQuiz(null); setOfflineAnswers({}); }}>{tr3('Cancel', 'Annuler', 'إلغاء')}</button>
          </div>
          <p className="muted">{tr3('Answers are saved encrypted on this device. Correct answers and XP are confirmed only after reconnection and server grading.', 'Les réponses sont enregistrées chiffrées sur cet appareil. Les réponses correctes et les XP ne sont confirmés qu’après reconnexion et correction serveur.', 'تُحفظ الإجابات مشفرة على هذا الجهاز. لا تُؤكَّد الإجابات الصحيحة ونقاط الخبرة إلا بعد إعادة الاتصال والتصحيح على الخادم.')}</p>
        </div>}
      </div>}
    </section>
    <p className="export-note"><Check size={16} /> {tr3('All reports are generated from your own saved learning activity.', 'Tous les rapports proviennent de votre propre activité enregistrée.', 'كل التقارير تُنشأ من نشاطك التعليمي المحفوظ.')}</p>
  </>
}

function PreferencesPage({ profile, save, busy }) {
  const [goals, setGoals] = useState(profile.goals)
  const [language, setLanguage] = useState(profile.language)
  const [chosen, setChosen] = useState(profile.subjects)
  const [minutes, setMinutes] = useState(profile.study_minutes)
  const toggle = (subject) => setChosen((current) => current.includes(subject)
    ? current.filter((item) => item !== subject) : [...current, subject])
  const offlineKey = `studypilot.offline.${profile?.username || 'anon'}`
  const [offlineInfo, setOfflineInfo] = useState(() => {
    try { return localStorage.getItem(offlineKey) ? (language === 'fr' ? 'Le pack hors ligne est stocké sur cet appareil pour ce compte.' : language === 'ar' ? 'حزمة دون اتصال محفوظة على هذا الجهاز لهذا الحساب.' : 'Offline pack is stored on this device for this account.') : (language === 'fr' ? 'Aucun pack hors ligne stocké sur cet appareil.' : language === 'ar' ? 'لا حزمة دون اتصال محفوظة على هذا الجهاز.' : 'No offline pack stored on this device.') } catch { return language === 'fr' ? 'Stockage hors ligne indisponible.' : language === 'ar' ? 'التخزين دون اتصال غير متاح.' : 'Offline storage unavailable.' }
  })
  const langName = language === 'fr' ? 'Français' : language === 'ar' ? 'العربية' : 'English'
  const tr3 = (en, fr, ar) => (language === 'fr' ? fr : language === 'ar' ? ar : en)
  return <><div className="page-heading"><div><span className="eyebrow">{tr3('LEARNING YOUR WAY', 'APPRENDRE À VOTRE FAÇON', 'تعلّم بأسلوبك')}</span><h1>{tr3('Your preferences', 'Vos préférences', 'تفضيلاتك')}</h1>
    <p>{tr3('Update your goals and routine whenever your plans change.', 'Mettez à jour vos objectifs et votre routine dès que vos plans changent.', 'حدّث أهدافك وروتينك كلما تغيرت خططك.')}</p></div><span className="heading-icon"><Settings2 size={28} /></span></div>
    <section className="surface inner-card profile-strip">
      <span className="avatar profile-avatar" aria-hidden="true">{(profile.username || 'S').slice(0, 1).toUpperCase()}</span>
      <div><strong>{profile.username}</strong><small>{tr3('Interface language:', 'Langue d’interface :', 'لغة الواجهة:')} {langName} · {profile.study_minutes || minutes} {tr3('min/day', 'min/jour', 'دقيقة/يوم')}</small></div>
    </section>
    <form className="preference-form" onSubmit={(event) => {
      event.preventDefault(); save({ goals, language, subjects: chosen, study_minutes: minutes })
    }}>
      <div className="settings-grid">
        <section className="surface inner-card">
          <div className="card-heading"><div><span className="eyebrow">{tr3('GENERAL', 'GÉNÉRAL', 'عام')}</span><h3>{tr3('Goals & routine', 'Objectifs et routine', 'الأهداف والروتين')}</h3></div></div>
          <label htmlFor="preference-goals">{tr3('Learning goals', 'Objectifs d’apprentissage', 'أهداف التعلم')}</label><textarea id="preference-goals" required maxLength={500}
            rows={3} value={goals} onChange={(event) => setGoals(event.target.value)} />
          <label htmlFor="preference-minutes">{tr3('Daily study time', 'Temps d’étude quotidien', 'وقت الدراسة اليومي')}</label>
          <select id="preference-minutes" value={minutes} onChange={(event) => setMinutes(Number(event.target.value))}>
            {[15, 30, 45, 60, 90, 120, 180].map((value) => <option key={value} value={value}>{value} {tr3('minutes', 'minutes', 'دقائق')}</option>)}
          </select>
        </section>
        <section className="surface inner-card">
          <div className="card-heading"><div><span className="eyebrow">{tr3('LANGUAGE', 'LANGUE', 'اللغة')}</span><h3>Language / Langue / اللغة</h3></div></div>
          <label htmlFor="preference-language">{tr3('Preferred language for AI responses', 'Langue préférée pour les réponses IA', 'اللغة المفضلة لردود الذكاء الاصطناعي')}</label>
          <select id="preference-language" value={language} onChange={(event) => setLanguage(event.target.value)}>
            <option value="en">English</option><option value="fr">Français</option><option value="ar">العربية</option>
          </select>
          <fieldset className="subject-grid"><legend>{tr3('Subjects of interest', 'Centres d’intérêt', 'مواضيع الاهتمام')}</legend>
            {subjects.map((subject) => <label key={subject} className={`subject-choice ${chosen.includes(subject) ? 'selected' : ''}`}>
              <input type="checkbox" checked={chosen.includes(subject)} onChange={() => toggle(subject)} />{subject}</label>)}</fieldset>
        </section>
      </div>
      <button className="button primary" type="submit">{tr3('Save preferences', 'Enregistrer les préférences', 'احفظ التفضيلات')} <Check size={17} /></button>
    </form>
    <section className="surface inner-card top-gap">
      <div className="card-heading"><div><span className="eyebrow">{tr3('OFFLINE STORAGE', 'STOCKAGE HORS LIGNE', 'التخزين دون اتصال')}</span><h3>{tr3('Offline study pack', 'Pack d’étude hors ligne', 'حزمة الدراسة دون اتصال')}</h3></div></div>
      <p className="muted">{tr3('Offline packs are stored locally in this browser and scoped to the signed-in account name. Remove them on shared devices. AI generation/grading requires connection.', 'Les packs hors ligne sont stockés localement dans ce navigateur, liés au compte connecté. Supprimez-les sur les appareils partagés. La génération et la correction par IA requièrent une connexion.', 'تُحفظ حزم عدم الاتصال محلياً في هذا المتصفح ومرتبطة بالحساب المسجل. احذفها على الأجهزة المشتركة. يتطلب التوليد والتصحيح بالذكاء الاصطناعي الاتصال.')}</p>
      <p className="muted" role="status">{offlineInfo}</p>
      <button className="button outline" type="button" onClick={() => { localStorage.removeItem(offlineKey); setOfflineInfo('Offline pack removed from this device.') }}>{tr3('Remove offline pack', 'Supprimer le pack hors ligne', 'احذف حزمة دون اتصال')}</button>
    </section></>
}

export default function App() {
  const [user, setUser] = useState(undefined)
  const [status, setStatus] = useState(null)
  const [view, setView] = useState('dashboard')
  const [selectedCourse, setSelectedCourse] = useState(null)
  const [selectedCourseTab, setSelectedCourseTab] = useState(0)
  const [mistakeIntent, setMistakeIntent] = useState({ courseId: '', attemptId: '' })
  const [courseToolOptions, setCourseToolOptions] = useState({ tutorMode: 'tutor', generatedQuiz: null })
  const [planModeIntent, setPlanModeIntent] = useState('regular')
  const [globalTutorMode, setGlobalTutorMode] = useState('tutor')
  const [pendingTool, setPendingTool] = useState(null)
  const [exportOfflineFocus, setExportOfflineFocus] = useState(false)
  const [focusCourseTitle, setFocusCourseTitle] = useState(false)
  const [courses, setCourses] = useState([])
  const [dashboard, setDashboard] = useState(null)
  const [results, setResults] = useState([])
  const [conversations, setConversations] = useState([])
  const [query, setQuery] = useState('')
  const [searchResults, setSearchResults] = useState(null)
  const [busy, setBusy] = useState(false)
  const busyCountRef = useRef(0)
  const [noticeState, setNoticeState] = useState(null)
  // Accepts a plain string (sanitized at render) or an Error/error-like
  // object carrying a stable code + details (localized by code at render).
  const setNotice = (value) => {
    if (!value) { setNoticeState(null); return }
    if (typeof value === 'object' && (value instanceof Error || value.code || value.details)) {
      setNoticeState({ error: value, fileName: value.fileName || '' })
    } else {
      setNoticeState({ text: String(value?.message || value) })
    }
  }
  const [menuOpen, setMenuOpen] = useState(false)
  const [themeMode, setThemeMode] = useState(() => {
    try { return localStorage.getItem('studypilot.theme') || 'system' } catch { return 'system' }
  })
  useEffect(() => {
    const root = document.documentElement
    if (themeMode === 'light' || themeMode === 'dark') root.dataset.theme = themeMode
    else delete root.dataset.theme
    try {
      if (themeMode === 'system') localStorage.removeItem('studypilot.theme')
      else localStorage.setItem('studypilot.theme', themeMode)
    } catch { /* private mode: theme simply will not persist */ }
  }, [themeMode])
  const themeIsDark = themeMode !== 'light'
  const [isMobile, setIsMobile] = useState(false)
  useEffect(() => {
    const mq = window.matchMedia?.('(max-width: 690px)')
    if (!mq) return undefined
    const update = () => setIsMobile(mq.matches)
    update()
    mq.addEventListener?.('change', update)
    return () => mq.removeEventListener?.('change', update)
  }, [])
  // The drawer layout applies up to 1024px (CSS), wider than the ≤690px
  // bottom-nav breakpoint above — scroll lock must follow the drawer.
  const [isDrawerWidth, setIsDrawerWidth] = useState(false)
  useEffect(() => {
    const mq = window.matchMedia?.('(max-width: 1024px)')
    if (!mq) return undefined
    const update = () => setIsDrawerWidth(mq.matches)
    update()
    mq.addEventListener?.('change', update)
    return () => mq.removeEventListener?.('change', update)
  }, [])
  // Mobile drawer a11y: lock background scroll, Escape closes and returns
  // focus to the opener, focus moves into the drawer on open.
  useEffect(() => {
    if (!menuOpen || !isDrawerWidth) return undefined
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKey = (event) => {
      if (event.key === 'Escape') {
        setMenuOpen(false)
        document.querySelector('.menu-button')?.focus({ preventScroll: true })
      }
    }
    document.addEventListener('keydown', onKey)
    // preventScroll: focusing the close button must never scroll the
    // drawer sideways (brand overflow used to shift all items left).
    const drawer = document.querySelector('.sidebar')
    if (drawer) drawer.scrollLeft = 0
    document.querySelector('.sidebar .mobile-close')?.focus({ preventScroll: true })
    return () => {
      document.body.style.overflow = previousOverflow
      document.removeEventListener('keydown', onKey)
    }
  }, [menuOpen, isDrawerWidth])
  const currentStatus = courses.find((course) => course.id === selectedCourse)?.status
  // Pre-login there is no profile language yet: fall back to the browser
  // language (as AuthScreen does) so auth errors are localized too.
  const lang = user?.language
    || (navigator.language?.startsWith('fr') ? 'fr' : navigator.language?.startsWith('ar') ? 'ar' : 'en')
  const t = words[lang] || words.en

  const refresh = async () => {
    const [courseData, dashData, resultData, messageData] = await Promise.all([
      api('/courses/'), api('/dashboard/'), api('/quiz/results/'), api('/conversations/'),
    ])
    setCourses(courseData.courses)
    setDashboard(dashData)
    setResults(resultData.results)
    setConversations(messageData.conversations)
  }
  // Render free-tier cold start: while the backend wakes (~1 min), show a
  // localized "Connecting…" state instead of a bare spinner. Bounded
  // probe (6s timeout, 4s spacing, max 24 tries), deduped by the mount
  // effect + cancellation; when the backend is already up the first probe
  // succeeds before the 1.2s reveal delay, so nothing flashes or blocks.
  const [backendSlow, setBackendSlow] = useState(false)
  useEffect(() => {
    let cancelled = false
    const reveal = setTimeout(() => { if (!cancelled) setBackendSlow(true) }, 1200)
    const probe = async () => {
      for (let attempt = 0; attempt < 24 && !cancelled && userRef.current === undefined; attempt += 1) {
        try {
          const ctrl = new AbortController()
          const timeout = setTimeout(() => ctrl.abort(), 6000)
          const res = await fetch('/api/health/', { signal: ctrl.signal, cache: 'no-store' })
          clearTimeout(timeout)
          if (res.ok) { if (!cancelled) setBackendSlow(false); return }
        } catch { /* still waking — bounded loop below */ }
        await new Promise((resolve) => setTimeout(resolve, 4000))
      }
    }
    probe()
    return () => { cancelled = true; clearTimeout(reveal) }
  }, [])
  // Boot must never gate rendering indefinitely (observed on iOS Safari
  // normal browsing: stuck on "Connecting…" while Private Browsing, with
  // no service worker, loaded instantly). If auth bootstrap has not
  // resolved in 10s, render the app shell provisionally (auth screen)
  // with a Retry affordance; the bootstrap keeps running in the
  // background and upgrades the session silently when it resolves.
  const bootAttemptRef = useRef(0)
  const userRef = useRef(undefined)
  useEffect(() => { userRef.current = user }, [user])
  const [bootDegraded, setBootDegraded] = useState(false)
  const runBoot = () => {
    const attempt = ++bootAttemptRef.current
    // Bounded bootstrap: abort after 10s so a hung request cannot hold
    // the boot promise (and the UI) open forever; the degraded shell +
    // Retry affordance take over meanwhile (see bootDegraded below).
    const ctrl = new AbortController()
    const bootTimer = setTimeout(() => ctrl.abort(), 10000)
    api('/auth/csrf/', { signal: ctrl.signal }).then(() => api('/auth/me/', { signal: ctrl.signal })).then((current) => {
      clearTimeout(bootTimer)
      if (bootAttemptRef.current !== attempt) return
      setUser((prev) => {
        if (prev !== undefined) return prev
        return current?.username ? current : null
      })
      if (current?.username && current.onboarded && userRef.current?.username !== current.username) {
        refresh().catch((error) => setNotice(error.message))
      }
    }).catch(() => {
      clearTimeout(bootTimer)
      if (bootAttemptRef.current === attempt) {
        setUser((prev) => (prev === undefined ? null : prev))
      }
    })
    api('/status/').then(setStatus).catch(() => {})
  }
  useEffect(() => {
    runBoot()
    const timer = setTimeout(() => { if (userRef.current === undefined) setBootDegraded(true) }, 10000)
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  useEffect(() => {
    const onKey = (event) => {
      if (event.key === '/' && user?.onboarded && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) {
        event.preventDefault(); setView('search'); setSelectedCourse(null); setTimeout(() => document.getElementById('global-search')?.focus(), 0)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [user])
  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr'
  }, [lang])

  // Service worker: production only. In dev, an old worker once served stale
  // modules from cache forever (dev URLs are unhashed), so dev actively
  // unregisters any old worker and drops its caches to always run current source.
  useEffect(() => {
    if (!('serviceWorker' in navigator)) return
    if (import.meta.env.PROD) {
      // Versioned script URL: forces browsers to fetch a fresh worker
      // script after fixes, bypassing any stale HTTP-cached copy that
      // could keep a broken worker in control. Keep ?v= in step with
      // CACHE_NAME bumps in public/service-worker.js.
      navigator.serviceWorker.register('/service-worker.js?v=7')
        .then((registration) => { registration.update().catch(() => {}) })
        .catch(() => {})
    } else {
      navigator.serviceWorker.getRegistrations()
        .then((registrations) => registrations.forEach((r) => r.unregister()))
        .catch(() => {})
      if ('caches' in window) {
        caches.keys()
          .then((keys) => keys.filter((k) => k.startsWith('studypilot-shell')).forEach((k) => caches.delete(k)))
          .catch(() => {})
      }
    }
  }, [])

  const syncOfflineAttempts = async () => {
    if (!user || !navigator.onLine) return
    const accountKey = `studypilot.offline.${user.username}`
    try {
      const pendingCountRaw = await countPendingAttempts(accountKey)
      const pending = await listPendingAttempts(accountKey)
      if (!pending.length) {
        if (pendingCountRaw > 0) setNotice('Pending offline attempts are encrypted. Unlock your offline pack to sync them.')
        return
      }
      const stored = await getOfflinePackDb(accountKey)
      const packId = stored?.pack_id || JSON.parse(localStorage.getItem(accountKey) || '{}').pack_id
      if (!packId) { setNotice('Offline attempts are waiting, but no server pack is registered. Reconnect and save the offline pack.'); return }
      const payload = { attempts: pending.map((a) => ({ pack_id: packId, client_attempt_id: a.client_attempt_id, quiz_id: a.quiz_id, answers: a.answers, payload_hash: a.payload_hash })) }
      const data = await api('/offline/sync/', { method: 'POST', body: payload })
      const failed = []
      for (const r of (data.results || [])) {
        if (!r.client_attempt_id) continue
        if (r.status === 'synced' || r.status === 'duplicate') await markAttemptSynced(r.client_attempt_id, r.status)
        else failed.push(r)
      }
      if ((data.results || []).some((r) => r.status === 'synced')) { await refresh() }
      else if (failed.length) setNotice(failed[0].message || 'Offline sync needs attention. Your answers are still saved on this device.')
    } catch {}
  }
  useEffect(() => {
    if (!user) return
    syncOfflineAttempts()
    window.addEventListener('online', syncOfflineAttempts)
    return () => window.removeEventListener('online', syncOfflineAttempts)
  }, [user])
  useEffect(() => {
    // 'extracting' MUST be polled too: PDF courses pass through extraction
    // between queued and processing, and omitting it froze the UI at the
    // extraction percentage forever (backend ready, frontend stuck).
    if (!selectedCourse || !['queued', 'processing', 'extracting'].includes(currentStatus)) return
    let active = true
    let timer
    const poll = async () => {
      try {
        const data = await api(`/courses/${selectedCourse}/status/`)
        if (!active) return
        setCourses((previous) => previous.map((course) => course.id === selectedCourse
          ? { ...course, status: data.status, progress: data.progress, total: data.total, message: data.message, error_code: data.error_code || '', retry_after: data.retry_after || 0 } : course))
        if (data.status === 'ready') {
          await refresh()
        } else if (data.status === 'failed') {
          setNotice({ code: data.error_code || '', message: data.message || '', fileName: '' })
        } else {
          timer = setTimeout(poll, data.retry_after > 10 ? Math.min(data.retry_after * 1000, 30000) : 3000)
        }
      } catch (error) {
        if (active) timer = setTimeout(poll, 5000)
      }
    }
    poll()
    return () => { active = false; clearTimeout(timer) }
  }, [selectedCourse, currentStatus])
  const task = async (callback, options = {}) => {
    setNotice(''); busyCountRef.current += 1; setBusy(true)
    let waited = 0
    try {
      for (;;) {
        try { return await callback() } catch (error) {
          const code = error?.code || ''
          // Daily exhaustion is NOT a temporary wait: retrying every few
          // seconds only burns requests against a reset hours away.
          // Surface it immediately (localized daily-limit copy + the
          // provider's reliable retry time) instead of polling.
          if (code === 'quota_exceeded' || error?.kind === 'daily') throw error
          const retryable = code === 'rate_limited' || code === 'quota_deferred' || code === 'provider_error'
            || /rate.?limit|quota|retry in about/i.test(error?.message || '')
          if (!retryable) throw error
          // Honor the provider/scheduler wait as-is (within the 240s
          // budget): re-posting early only repeats the same 429.
          const rawDelay = Number(error?.retryAfter)
          const delay = Number.isFinite(rawDelay) && rawDelay > 0 ? rawDelay : 5
          if (waited + delay > 240) throw error
          waited += delay
          // Queued: keep the busy indicator running and resume automatically
          // instead of surfacing a recoverable quota delay as an error.
          await new Promise((resolve) => setTimeout(resolve, delay * 1000))
        }
      }
    } catch (error) {
      if (options.onError) options.onError(error)
      else setNotice(error)
      return null
    }
    finally { busyCountRef.current = Math.max(0, busyCountRef.current - 1); setBusy(busyCountRef.current > 0) }
  }
  const navigate = (target, options = {}) => {
    setPlanModeIntent(options.planMode || 'regular')
    if (target === 'tutor' && options.tutorMode) setGlobalTutorMode(options.tutorMode)
    setExportOfflineFocus(!!options.offlineFocus)
    setPendingTool(null)
    setView(target); setSelectedCourse(null); setFocusCourseTitle(!!options.focusCourseTitle); setMenuOpen(false); window.scrollTo(0, 0)
  }
  const openCourse = (id, tab = 0, options = {}) => {
    setPendingTool(null)
    setCourseToolOptions({ tutorMode: options.tutorMode || 'tutor', generatedQuiz: options.generatedQuiz || null })
    setSelectedCourse(id); setSelectedCourseTab(tab); setView('courses'); setMenuOpen(false)
    window.scrollTo(0, 0)
  }
  const openCourseFromList = (id, tab = 0, options = {}) => {
    if (pendingTool && tab === 0 && !options.tutorMode && !options.generatedQuiz) {
      openCourse(id, pendingTool.tab, pendingTool.options)
    } else {
      openCourse(id, tab, options)
    }
  }
  const openMistakes = (courseId = '', attemptId = '') => {
    setMistakeIntent({ courseId: courseId || '', attemptId: attemptId || '' })
    setSelectedCourse(null); setView('mistakes'); setMenuOpen(false); window.scrollTo(0, 0)
  }
  const openToolCourse = (tab, options = {}, toolKey = '') => {
    const ready = courses.filter((item) => !item.status || item.status === 'ready')
    const current = courses.find((item) => item.id === selectedCourse)
    if (current) { openCourse(current.id, tab, options); return }
    if (ready.length === 1) { openCourse(ready[0].id, tab, options); return }
    setPendingTool({ tab, options, toolKey })
    setSelectedCourse(null); setView('courses'); setMenuOpen(false); window.scrollTo(0, 0)
  }
  const openCorrectiveQuiz = async (data, courseId) => {
    await refresh().catch(() => {})
    openCourse(courseId, 2, { generatedQuiz: data })
  }
  const run = (path, data) => task(() => api(path, { method: 'POST', body: data }))
  const exportPdf = (type, id) => task(() => downloadReport(type, id))
  const performSearch = (term) => task(async () => {
    const data = await api(`/search/?q=${encodeURIComponent(term)}`)
    setSearchResults(data.results)
  })
  const auth = (path, credentials) => task(async () => {
    const data = await api(path, { method: 'POST', body: credentials })
    setUser(data)
    if (data.onboarded) await refresh()
  })
  const saveOnboarding = (data) => task(async () => {
    const current = await api('/onboarding/', { method: 'POST', body: data })
    setUser(current); await refresh(); setView('dashboard')
  })
  const savePreferences = (data) => task(async () => {
    const current = await api('/onboarding/', { method: 'POST', body: data })
    setUser(current); await refresh()
  })
  const upload = (body, onError) => task(async () => {
    const data = await api('/courses/analyze/', { method: 'POST', body })
    await refresh(); openCourse(data.course_id)
    if (data.status === 'failed') setNotice(uiText(lang).analysisFailedBody)
    return data
  }, { onError })
  const retry = (id) => task(async () => {
    await api(`/courses/${id}/retry/`, { method: 'POST' })
    await refresh()
  })
  const signout = () => task(async () => {
    const name = user?.username
    if (name) {
      try {
        const pending = await countPendingAttempts(`studypilot.offline.${name}`)
        if (pending > 0) {
          const ok = window.confirm(`You have ${pending} pending offline attempt(s) not synced. Sign out will remove local offline data from this session. Press OK to continue, or Cancel to stay signed in and sync first.`)
          if (!ok) return
        }
      } catch {}
    }
    await api('/auth/logout/', { method: 'POST' })
    if (name) {
      localStorage.removeItem(`studypilot.offline.${name}`)
      try { await clearAccountOfflineData(`studypilot.offline.${name}`) } catch {}
    }
    localStorage.removeItem('studypilot.offline.current')
    lockAllPacks()
    setUser(null); setCourses([]); setDashboard(null); setSelectedCourse(null); setView('dashboard')
  })
  const connectingText = lang === 'fr' ? 'Connexion à StudyPilot AI…' : lang === 'ar' ? 'جارٍ الاتصال بـ StudyPilot AI…' : 'Connecting to StudyPilot AI…'
  const authScreen = <AuthScreen themeIsDark={themeIsDark} onCycleTheme={() => setThemeMode((m) => (m === 'system' ? 'light' : m === 'light' ? 'dark' : 'system'))} onAuth={auth} busy={busy} notice={<Notice notice={noticeState} lang={lang} clear={() => setNotice('')} />} />
  if (user === undefined && bootDegraded) return <><a className="skip-link" href="#main">{t.skipToMain}</a><div className="boot-retry-bar" role="alert"><span>{connectingText}</span><button type="button" className="button outline small" onClick={() => runBoot()}>{lang === 'fr' ? 'Réessayer' : lang === 'ar' ? 'حاول مجدداً' : 'Try again'}</button></div>{authScreen}</>
  if (user === undefined) return <div className="loading-screen" role="status"><Brand /><span className="spinner" /> {backendSlow ? connectingText : t.loadingSpace}</div>
  if (!user) return <><a className="skip-link" href="#main">{t.skipToMain}</a>{authScreen}</>
  if (!user.onboarded) return <><a className="skip-link" href="#main">{t.skipToMain}</a><Onboarding user={user} save={saveOnboarding} busy={busy} lang={lang} themeIsDark={themeIsDark} onCycleTheme={() => setThemeMode((m) => (m === 'system' ? 'light' : m === 'light' ? 'dark' : 'system'))} notice={<Notice notice={noticeState} lang={lang} clear={() => setNotice('')} />} /></>
  const currentCourse = courses.find((course) => course.id === selectedCourse)
  const readyCourses = courses.filter((course) => !course.status || course.status === 'ready')
  const activeNav = view === 'tutor'
    ? (globalTutorMode === 'teach_back' ? 'teachback' : 'tutor')
    : view === 'mistakes' || (view === 'courses' && currentCourse && selectedCourseTab === 5) ? 'mistakes'
    : view === 'courses' && currentCourse && selectedCourseTab === 4 ? 'dna'
    : view === 'courses' && currentCourse && selectedCourseTab === 3 && courseToolOptions.tutorMode === 'teach_back' ? 'teachback'
    : view === 'courses' ? 'courses'
    : view === 'plan' ? 'plan'
    : view === 'exports' ? 'exports'
    : view
  const pendingToolText = pendingTool ? {
    teachback: {
      en: 'Choose a course to continue to Teach Back AI.', fr: 'Choisissez un cours pour continuer vers Teach Back AI.', ar: 'اختر مقرراً للمتابعة إلى Teach Back AI.',
    },
    dna: {
      en: 'Choose a course to open Knowledge DNA.', fr: 'Choisissez un cours pour ouvrir l’ADN des connaissances.', ar: 'اختر مقرراً لفتح خريطة المعرفة.',
    },
  }[pendingTool.toolKey === 'dna' ? 'dna' : 'teachback'][lang] || '' : ''
  return <div className="app-shell">
    <a className="skip-link" href="#main">{t.skipToMain}</a>
    <aside className={`sidebar ${menuOpen ? 'open' : ''}`} aria-label={t.mainNav}>
      <div className="sidebar-brand"><Brand lang={lang} /><button className="icon-button mobile-close" aria-label={t.closeMenu} onClick={() => setMenuOpen(false)}><X size={20} /></button></div>
      <nav>
      <div className="sidebar-label">{t.workspaceLabel}</div>
      {navigation.filter((item) => ['dashboard', 'courses', 'search', 'progress', 'tutor', 'plan'].includes(item.id)).map(({ id, icon: Icon, label }) => <button key={id}
        className={`nav-item ${activeNav === id ? 'active' : ''}`} aria-current={activeNav === id ? 'page' : undefined}
        onClick={() => navigate(id)}><Icon size={20} strokeWidth={1.9} /><span>{t[label]}</span></button>)}
      <div className="sidebar-label">{t.learningToolsLabel}</div>
        <button type="button" className={`nav-item ${activeNav === 'dna' ? 'active' : ''}`} aria-current={activeNav === 'dna' ? 'page' : undefined} onClick={() => openToolCourse(4, {}, 'dna')}><Brain size={20} strokeWidth={1.9} /><span>{t.dna}</span></button>
        <button type="button" className={`nav-item ${activeNav === 'mistakes' ? 'active' : ''}`} aria-current={activeNav === 'mistakes' ? 'page' : undefined} onClick={() => openMistakes()}><FileQuestion size={20} strokeWidth={1.9} /><span>{t.mistakes}</span></button>
        <button type="button" className={`nav-item ${activeNav === 'teachback' ? 'active' : ''}`} aria-current={activeNav === 'teachback' ? 'page' : undefined} onClick={() => openToolCourse(3, { tutorMode: 'teach_back' }, 'teachback')}><MessageCircle size={20} strokeWidth={1.9} /><span>{t.teachback}</span></button>
      {navigation.filter((item) => ['exports', 'preferences'].includes(item.id)).map(({ id, icon: Icon, label }) => <button key={id}
        className={`nav-item ${activeNav === id ? 'active' : ''}`} aria-current={activeNav === id ? 'page' : undefined}
        onClick={() => navigate(id)}><Icon size={20} strokeWidth={1.9} /><span>{t[label]}</span></button>)}
      </nav>
      <div className="sidebar-bottom"><div className="sidebar-promo"><div className="promo-level"><Trophy size={18} /><strong>Level {dashboard?.stats?.level || 1}</strong></div>
        <div className="promo-bar" role="progressbar" aria-label={t.progressNextLevel} aria-valuemin={0} aria-valuemax={100} aria-valuenow={(dashboard?.stats?.xp || 0) % 100}><span style={{ width: `${(dashboard?.stats?.xp || 0) % 100}%` }} /></div>
        <p>{(dashboard?.stats?.xp || 0) % 100} / 100 XP</p></div>
        <button className="nav-item signout" onClick={signout}><LogOut size={20} />{t.signout}</button></div>
    </aside>
    {menuOpen && <button className="sidebar-backdrop" aria-label={t.closeMenu} onClick={() => setMenuOpen(false)} />}
    <div className="main-column">
      <header className="topbar"><button className="icon-button menu-button" aria-label={t.openMenu} aria-haspopup="true" aria-expanded={menuOpen} onClick={() => setMenuOpen(true)}><Menu size={22} /></button>
        <div className="breadcrumb">{t.yourWorkspace} <span>/</span> <strong>{currentCourse ? currentCourse.title : t[view]}</strong></div>
        <div className="topbar-actions"><button className="topbar-search" onClick={() => navigate('search')} aria-label={t.searchAllMaterials}>
          <Search size={18} /><span>{t.searchAnything}</span><kbd>/</kbd></button>
          <button type="button" className="icon-button theme-toggle" aria-label={t.themeToggle}
            title={themeMode === 'dark' ? t.themeDark : themeMode === 'light' ? t.themeLight : t.themeSystem}
            onClick={() => setThemeMode((m) => (m === 'system' ? 'light' : m === 'light' ? 'dark' : 'system'))}>
            {themeIsDark ? <Sun size={18} /> : <Moon size={18} />}</button>
          <label className="topbar-lang"><span className="sr-only">{t.languageLabel}</span>
            <select aria-label={t.languageLabel} value={user?.language || 'en'} onChange={(e) => savePreferences({ goals: user.goals, subjects: user.subjects, study_minutes: user.study_minutes, language: e.target.value })}>
              <option value="en">EN</option><option value="fr">FR</option><option value="ar">AR</option>
            </select>
          </label>
          <span className="topbar-level"><Sparkles size={16} /> Lvl {dashboard?.stats?.level || 1}</span>
          <span className="avatar" aria-label={`Signed in as ${user.username}`}>{user.username.slice(0, 1).toUpperCase()}</span></div>
      </header>
      {status?.mode === 'demonstration' && <div className="mode-banner" role="status">{uiText(lang).previewBanner}</div>}
      <main id="main" tabIndex="-1" className={`main-content ${view === 'dashboard' ? 'dash-bleed' : ''}`}>
        <Notice notice={noticeState} lang={lang} clear={() => setNotice('')} />
        {view === 'dashboard' && <Dashboard data={dashboard ? { ...dashboard, profile: { ...(dashboard.profile || {}), ...user } } : { profile: user, stats: {} }} onNavigate={navigate} onCourse={openCourse} onMistakes={openMistakes} onLanguageChange={(language) => savePreferences({ goals: user.goals, subjects: user.subjects, study_minutes: user.study_minutes, language })} />}
        {view === 'courses' && (currentCourse
          ? <CourseDetail key={currentCourse.id} course={currentCourse} courses={readyCourses} initialTab={selectedCourseTab} back={() => { setSelectedCourse(null); setSelectedCourseTab(0) }}
            run={run} busy={busy} refresh={refresh} history={conversations} results={results} notify={setNotice}
            exportPdf={exportPdf} retry={retry} user={user} stats={dashboard?.stats}
            onOpenMistakes={openMistakes} onCorrectiveGenerated={openCorrectiveQuiz}
            onTabChange={setSelectedCourseTab}
            onTutorModeChange={(mode) => setCourseToolOptions((prev) => ({ ...prev, tutorMode: mode }))}
            initialTutorMode={courseToolOptions.tutorMode} initialGeneratedQuiz={courseToolOptions.generatedQuiz} />
          : <>{pendingTool && <section className="surface inner-card tool-selector-banner" role="status"><strong>{pendingToolText}</strong></section>}
            <CourseList courses={courses} open={openCourseFromList} onUpload={upload} busy={busy} autofocus={focusCourseTitle} lang={lang} /></>)}
        {view === 'search' && <div><SearchPage query={query} setQuery={setQuery} results={searchResults} lang={lang}
          perform={performSearch} busy={busy} open={(item) => openCourse(item.course_id,
            item.type === 'quiz' ? 2 : item.type === 'conversation' ? 3 : item.type === 'notes' ? 1 : 0)} /></div>}
        {view === 'mistakes' && <MistakeDetectivePage key={`${mistakeIntent.courseId}-${mistakeIntent.attemptId}`} lang={user?.language || 'en'} run={run} busy={busy} notify={setNotice}
          initialCourseId={mistakeIntent.courseId} initialAttemptId={mistakeIntent.attemptId}
          onCorrectiveGenerated={openCorrectiveQuiz} onOpenCourse={openCourse} />}
        {view === 'progress' && <ProgressPage onNavigate={navigate} onOpenCourse={openCourse} onMistakes={openMistakes} courses={courses} lang={user?.language || 'en'} stats={dashboard?.stats || { xp: 0, level: 1, streak: 0, next_level_xp: 100,
          quizzes_completed: 0, correct_answers: 0, total_answers: 0, accuracy: 0, badges: [] }} results={results} />}
        {view === 'tutor' && <TutorPanel course={null} courses={readyCourses} history={conversations} run={run} busy={busy} refresh={refresh} notify={setNotice} stats={dashboard?.stats} lang={lang} mode={globalTutorMode} onModeChange={setGlobalTutorMode} />}
        {view === 'plan' && <PlanPage key={readyCourses[0]?.id || 'empty'} initialMode={planModeIntent} mode={planModeIntent} onModeChange={setPlanModeIntent} courses={readyCourses} profile={user} results={results} run={run} busy={busy} />}
        {view === 'exports' && <ExportPage courses={readyCourses} exportPdf={exportPdf} busy={busy} user={user} notify={setNotice} focusOffline={exportOfflineFocus} />}
        {view === 'preferences' && <PreferencesPage profile={user} save={savePreferences} busy={busy} />}
      </main>
      <footer className="app-footer"><span>© {new Date().getFullYear()} StudyPilot AI</span><span>{t.madeForLearn}</span></footer>
    </div>
    {isMobile && <nav className="mobile-bottom-nav" aria-label={t.mobileNavLabel}>
      <button type="button" className={`mnav ${view === 'dashboard' ? 'active' : ''}`} aria-current={view === 'dashboard' ? 'page' : undefined} onClick={() => navigate('dashboard')}><span className="mnav-icon"><LayoutDashboard size={20} /></span><span>{t.dashboard}</span></button>
      <button type="button" className={`mnav ${view === 'courses' ? 'active' : ''}`} aria-current={view === 'courses' ? 'page' : undefined} onClick={() => navigate('courses')}><span className="mnav-icon"><BookOpen size={20} /></span><span>{t.courses}</span></button>
      <button type="button" className="mnav" aria-haspopup="true" aria-expanded={menuOpen} onClick={() => setMenuOpen(true)}><span className="mnav-icon"><Menu size={20} /></span><span>{t.tools}</span></button>
      <button type="button" className={`mnav ${view === 'progress' ? 'active' : ''}`} aria-current={view === 'progress' ? 'page' : undefined} onClick={() => navigate('progress')}><span className="mnav-icon"><Trophy size={20} /></span><span>{t.progress}</span></button>
      <button type="button" className={`mnav ${view === 'preferences' ? 'active' : ''}`} aria-current={view === 'preferences' ? 'page' : undefined} onClick={() => navigate('preferences')}><span className="mnav-icon"><Settings2 size={20} /></span><span>{t.preferences}</span></button>
    </nav>}
    {busy && <div className="busy-bar" role="status" aria-label={t.loadingLabel} />}
  </div>
}
