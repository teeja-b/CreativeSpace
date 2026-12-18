"""
Course-finding chat for EduConnect: Understand -> Recommend -> Refine.

Course matching is deliberately NOT the tutor algorithm. Its two primary criteria are:
  1. Course content: what the learner wants to understand, study or achieve. This is read as
       subject   (broad area, e.g. Technology, Mathematics: a course category),
       topics    (specific content, e.g. Python, data analysis, algebra: CONCEPTS below, with synonyms),
       objective (what they want to achieve, e.g. pass an exam, a career skill, help a child).
  2. Learning style: visual, auditory, reading/writing or kinesthetic (hands-on).

Stage 1 (understand): if the content is missing or too broad to recommend well, or the learning style is
unknown, ask ONE question. The learning style the student gave in their EduConnect survey is used when they
haven't said one in the chat (and the reply says so).
Stage 2 (recommend, then refine): as soon as both are known, show real courses, then offer ONE optional
refinement per reply (experience level, budget, duration, educational level). Refinements narrow or re-rank
the results; they are never prerequisites and never replace the two primary criteria.

Rules shared with the tutor chat: the language model (the same Groq interpreter) only reads messages;
every course shown is a published database row, filtered and ranked by this code; prices, titles and levels
are never invented or changed; a message that changes nothing does not re-run the search.

Ranking uses only course data: content relevance (60%), learning-style fit (30%), refinements (10%).
Tutor criteria (availability, schedules, tutor ratings, hourly rates) play no part. The course's own
rating is used only to break ties.

Mandatory vs preference:
  mandatory   : content (no unrelated courses), "free only", "offline", a maximum budget (courses just
                above it are shown separately and labelled, never mixed in)
  preference  : learning style, experience level, duration, educational level, a flexible budget
                ("around Rs 500"): they rank results and are relaxed, with a clear note, when nothing fits.

A course is a dict built from the Course table (app._course_chat_catalogue):
  {id, title, description, category, level, duration, price, rating, total_students, offline_available,
   tutor_name, tutor_user_id, enrolled, sections: [section titles in order]}
"""
import re

import ai_prompt_matcher as apm
import chat_matcher as cm

ALT_MARGIN = cm.ALT_MARGIN        # "slightly above" a maximum budget, same as the tutor chat
FLEX_MARGIN = 0.25                # a flexible budget ("around Rs 500") also accepts up to 25% above it
MAX_RESULTS = 5
MAX_CLOSEST = 3
MAX_ALTERNATIVES = 3
AREA_QUESTION_MIN = 6             # ask "which area?" only for a broad subject with more courses than this...
AREA_QUESTION_AREAS = 3           # ...spread over at least this many areas

DIFFICULTIES = ['beginner', 'intermediate', 'advanced']
STYLES = ['visual', 'auditory', 'reading', 'kinesthetic']
STYLE_LABEL = {'visual': 'visual', 'auditory': 'auditory (listening and discussion)',
               'reading': 'reading/writing', 'kinesthetic': 'hands-on (kinesthetic)', 'mixed': 'mixed styles'}
STYLE_SHORT = {'visual': 'Visual', 'auditory': 'Auditory', 'reading': 'Reading/writing',
               'kinesthetic': 'Hands-on', 'mixed': 'Mixed styles'}
CATEGORIES = ['Mathematics', 'Science', 'English', 'Technology', 'History', 'Arts', 'Other']
QUICK_START = ['Mathematics', 'Science', 'English', 'Technology']

WELCOME = ("Hi! I'm EduConnect AI. Tell me what you'd like to learn and how you like to learn, for example "
           "“visual Python lessons” or “hands-on chemistry”. I'll show you matching courses "
           "straight away, and you can refine them after.")

# ------------------------------------------------------------------------------------ course content
# Specific topics, with the words a learner might use and the words that show a course covers it.
# This is vocabulary for understanding requests, not a list of recommendations: courses are always
# matched by their own title, description and section titles.
CONCEPTS = [
    # key, label, category, learner words, course words
    ('python', 'Python', 'Technology', r'python', r'python'),
    ('web', 'web development', 'Technology',
     r'web ?(dev\w*|design|sites?|pages?)|websites?|html|css|front[- ]?end|javascript|\bjs\b', r'\bweb\b|html|css|javascript'),
    ('mobile', 'mobile apps', 'Technology', r'mobile|android|\bios\b|app development|\bapps?\b', r'mobile|\bapps?\b'),
    ('data', 'data analysis', 'Technology',
     r'data (analysis|analytics|science|scien\w+|visuali[sz]ation)|analy[sz](e|ing|is) data|data analyst|\bdata\b',
     r'data (analys|analytic|scien|visuali)|statistic|analys|pandas'),
    ('ml', 'machine learning', 'Technology', r'machine learning|\bml\b|artificial intelligence|\bai\b', r'machine learning|\bai\b'),
    ('databases', 'databases and SQL', 'Technology', r'\bsql\b|databases?', r'\bsql\b|database'),
    ('algorithms', 'algorithms and data structures', 'Technology', r'algorithms?|data structures?', r'algorithm|data structure'),
    ('oop', 'object-oriented programming', 'Technology', r'object[- ]oriented|\boop\b', r'object-oriented'),
    ('git', 'Git and teamwork', 'Technology', r'\bgit(hub)?\b|version control', r'\bgit\b'),
    ('kids_coding', 'coding for kids', 'Technology', r'scratch|coding for (kids|children)|kids? coding', r'scratch|for kids'),
    ('computer_basics', 'computer basics', 'Technology', r'computer basics|basic computer|computer skills|use a computer', r'computer basics'),
    ('spreadsheets', 'spreadsheets', 'Technology', r'spreadsheets?|excel|google sheets', r'spreadsheet'),
    ('cyber', 'online safety', 'Technology', r'cyber|online safety|internet safety', r'cyber'),
    ('algebra', 'algebra', 'Mathematics', r'algebra|equations?|quadratics?', r'algebra|equation|quadratic'),
    ('geometry', 'geometry', 'Mathematics', r'geometry|shapes?|angles?', r'geometry|shapes'),
    ('trigonometry', 'trigonometry', 'Mathematics', r'trig\w*|sine|cosine', r'trigonometr'),
    ('calculus', 'calculus', 'Mathematics', r'calculus|differentiat\w*|integrat\w*|derivatives?', r'calculus|differentiat|integrat'),
    ('statistics', 'statistics and probability', 'Mathematics', r'statistic\w*|probabilit\w*|hypothesis', r'statistic|probabilit|hypothesis'),
    ('number', 'number skills', 'Mathematics', r'arithmetic|fractions?|decimals?|percentages?|number skills|mental maths|times tables',
     r'number|fraction|decimal|percentage|mental'),
    ('vectors', 'vectors and matrices', 'Mathematics', r'vectors?|matri(x|ces)|complex numbers?', r'vector|matri|complex number'),
    ('mechanics', 'mechanics', 'Mathematics', r'mechanics', r'mechanics'),
    ('sequences', 'sequences and series', 'Mathematics', r'sequences?|series', r'sequence|series'),
    ('functions', 'functions and graphs', 'Mathematics', r'functions?|graphs?', r'function|graph'),
    ('discrete', 'discrete maths', 'Mathematics', r'discrete', r'discrete'),
    ('physics', 'physics', 'Science', r'physics|astrophysics|quantum|relativity|gravity', r'physic|forces|electric|waves|energy|thermal|quantum|fields|astronomy|circuit'),
    ('chemistry', 'chemistry', 'Science', r'chemistry|chemical', r'chemi|atoms|periodic|acids|organic|reactions|equilibrium'),
    ('biology', 'biology', 'Science', r'biology|biological', r'biolog|cells|organisms|human body|genetic|ecology|homeostasis'),
    ('electricity', 'electricity and circuits', 'Science', r'electric\w*|circuits?', r'electric|circuit'),
    ('forces', 'forces and motion', 'Science', r'forces?|motion', r'forces|motion|mechanics'),
    ('genetics', 'genetics', 'Science', r'genetics?|\bdna\b|inheritance', r'genetic|inheritance'),
    ('organic', 'organic chemistry', 'Science', r'organic', r'organic'),
    ('astronomy', 'astronomy and space', 'Science', r'astronomy|space|planets?|stars', r'astronomy|space'),
    ('human_body', 'the human body', 'Science', r'human body|anatomy|organs', r'human body|homeostasis'),
    ('grammar', 'grammar', 'English', r'grammar|punctuation|tenses', r'grammar'),
    ('essays', 'essay writing', 'English', r'essays?|academic writing|writing skills', r'essay'),
    ('creative_writing', 'creative writing', 'English', r'creative writing|stor(y|ies)', r'creative'),
    ('literature', 'literature and poetry', 'English', r'literature|novels?|poe(try|ms?)|shakespeare', r'literature|poetry|shakespeare'),
    ('comprehension', 'reading comprehension', 'English', r'comprehension|reading skills', r'comprehension'),
    ('speaking', 'public speaking', 'English', r'public speaking|presentations?|speaking skills|speeches?', r'speaking'),
    ('vocabulary', 'vocabulary and spelling', 'English', r'vocabulary|spelling', r'vocabulary|spelling'),
    ('ielts', 'IELTS', 'English', r'ielts|toefl', r'ielts'),
    ('business_english', 'business English', 'English', r'business english|professional english', r'business english'),
    ('spanish', 'Spanish', 'English', r'spanish|espa\w+', r'spanish'),
    ('french', 'French', 'English', r'french|fran[cç]ais', r'french'),
    ('hindi', 'Hindi', 'English', r'hindi', r'hindi'),
    ('ww2', 'World War II', 'History', r'world war|ww2|wwii', r'world war'),
    ('cold_war', 'the Cold War', 'History', r'cold war', r'cold war'),
    ('mauritius', 'the history of Mauritius', 'History', r'mauritius|mauritian', r'mauritius'),
    ('ancient', 'ancient civilisations', 'History', r'ancient|egypt\w*|romans?|greeks?', r'ancient'),
    ('geography', 'geography', 'History', r'geography|maps?|climate', r'geography|maps|climate'),
    ('drawing', 'drawing', 'Arts', r'drawing|sketch\w*', r'drawing'),
    ('painting', 'painting', 'Arts', r'painting|\bpaint\b', r'painting'),
    ('music', 'music', 'Arts', r'music', r'music|piano'),
    ('piano', 'piano', 'Arts', r'piano', r'piano'),
    ('design', 'digital design', 'Arts', r'digital design|graphic design', r'design'),
    ('portfolio', 'art portfolio', 'Arts', r'portfolio', r'portfolio'),
    ('economics', 'economics', 'Other', r'economics?', r'economic'),
    ('accounting', 'accounting', 'Other', r'accounting|bookkeeping', r'accounting'),
    ('business', 'business studies', 'Other', r'business studies|entrepreneur\w*|\bbusiness\b(?! english)', r'business'),
    ('finance', 'personal finance', 'Other', r'personal finance|budgeting|money management|saving money', r'finance'),
]
CONCEPT = {k: {'key': k, 'label': lab, 'category': cat, 'user': re.compile(r'\b(' + u + r')', re.I),
               'course': re.compile(c, re.I)} for k, lab, cat, u, c in CONCEPTS}
# A topic that is part of a broader one: the broader one is dropped when both are mentioned
_NARROWER = {'electricity': 'physics', 'forces': 'physics', 'astronomy': 'physics', 'genetics': 'biology',
             'human_body': 'biology', 'organic': 'chemistry', 'piano': 'music', 'ml': 'data'}

# Broad subjects: the course category they mean. Only the subject is known, no topic yet.
BROAD = [
    (r'programming|coding|computer science|computing|technology|\btech\b|\bit\b|\bict\b|software', 'Technology', 'programming'),
    (r'\bmaths?\b|mathematics', 'Mathematics', 'maths'),
    (r'\bscience\b|sciences', 'Science', 'science'),
    (r'\benglish\b', 'English', 'English'),
    (r'\blanguages?\b|learn a language', 'English', 'languages'),
    (r'\bhistory\b|humanities', 'History', 'history'),
    (r'\barts?\b|creative', 'Arts', 'the arts'),
    (r'business|economics|finance', 'Other', 'business and economics'),
]
_BROAD = [(re.compile(r'\b(' + p + r')', re.I), cat, label) for p, cat, label in BROAD]
SUBJECT_CATEGORY = {   # interpreter subjects -> course category
    'mathematics': 'Mathematics', 'statistics': 'Mathematics', 'physics': 'Science', 'chemistry': 'Science',
    'biology': 'Science', 'science': 'Science', 'english': 'English', 'languages': 'English',
    'history': 'History', 'geography': 'History', 'computer science': 'Technology', 'art': 'Arts',
    'music': 'Arts', 'business': 'Other',
}

# Objectives: what the learner wants to achieve (not a topic). Course words show a course serves it.
OBJECTIVES = {
    'exam': ('exam preparation', re.compile(r'\b(exams?|tests?|revision|revise|past papers?|pass(ing)? my|prepare for|ielts|igcse|gcse|hsc|sc\b)', re.I),
             re.compile(r'exam|a-level|ielts|revision|past[- ]paper|preparation', re.I)),
    'kids': ('teaching young learners', re.compile(r'\b(my (child|son|daughter|kid)s?|for (kids|children)|young learners?|primary school)\b', re.I),
             re.compile(r'kids|young learners|children', re.I)),
    'career': ('career or work skills', re.compile(r'\b(career|job|work|professional|employ\w*|interview)\b', re.I),
               re.compile(r'business|professional|career|projects|teamwork', re.I)),
}
EDU_LEVEL_WORDS = {'a-level': re.compile(r'a-level|a level|\bib\b', re.I), 'university': re.compile(r'universit|undergrad', re.I),
                   'primary': re.compile(r'kids|young learners|children', re.I), 'secondary': re.compile(r'secondary|igcse|gcse', re.I)}
EDU_TO_DIFFICULTY = {'primary': {'beginner'}, 'secondary': {'beginner', 'intermediate'},
                     'a-level': {'intermediate', 'advanced'}, 'university': {'intermediate', 'advanced'}, 'adult': set()}

# ------------------------------------------------------------------------------------ learning style
# How a learner says it, and how a course shows it (its title / description).
_STYLE_ANSWER = [   # when answering the style question: any of these words
    ('visual', re.compile(r'\b(visual\w*|diagrams?|videos?|pictures?|charts?|watch\w*|see(ing)?|images?|graphics|animations?)\b', re.I)),
    ('auditory', re.compile(r'\b(auditory|audio|listen\w*|podcasts?|discuss\w*|talk\w*|lectures?|hear\w*|out loud|explain)\b', re.I)),
    ('kinesthetic', re.compile(r'\b(kin(a)?esthetic|hands[- ]on|practical|doing|projects?|experiments?|interactive|activit\w*|practi[cs]e|build\w*)\b', re.I)),
    ('reading', re.compile(r'\b(read\w*|writ\w*|notes|workbooks?|worksheets?|text ?books?|written|books?)\b', re.I)),
]
_STYLE_ANY = re.compile(r"\b(no preference|any(thing)?|doesn'?t matter|not sure|don'?t know|mix(ed|ture)?|all of (them|the above)|whatever|either)\b", re.I)
# In any other message only clear statements count ("reading comprehension" is a topic, not a style)
_STYLE_STATED = [
    ('visual', re.compile(r"\b(visual(ly)?|visual learner|(by|through|with|from) (watching|videos?|diagrams?|pictures?|seeing)|i like (videos|diagrams|pictures))\b", re.I)),
    ('auditory', re.compile(r"\b(auditory|auditory learner|(by|through|from) (listening|discussion|talking|hearing)|podcasts?|i like (listening|discussions?))\b", re.I)),
    ('kinesthetic', re.compile(r"\b(kin(a)?esthetic|hands[- ]on|(by|through|with) (doing|practice|practising|practicing|projects|experiments))\b", re.I)),
    ('reading', re.compile(r"\b(reading/writing|reading and writing|read/write|(by|through|from) (reading|writing|notes|taking notes|books)|i like (reading|taking notes)|workbooks?)\b", re.I)),
]
_STYLE_COURSE = [
    ('mixed', re.compile(r'mixed learning style', re.I)),
    ('visual', re.compile(r'visual|diagram|video|colour-coded|charts', re.I)),
    ('auditory', re.compile(r'auditory|talk-through|podcast|listening|discussion|out loud|recorded explanations', re.I)),
    ('kinesthetic', re.compile(r'kinesthetic|hands-on|practical|experiment|learning by doing|role-play|project', re.I)),
    ('reading', re.compile(r'reading/writing|workbook|worksheet|written notes|model answers', re.I)),
]

_DIFF_RE = [
    (re.compile(r"\b(beginners?|basics?|new to|starting out|from scratch|never (done|studied|learned|learnt)|no experience|complete novice|introduct\w*)\b", re.I), 'beginner'),
    (re.compile(r'\b(intermediate|some experience|know the basics|a bit of experience)\b', re.I), 'intermediate'),
    (re.compile(r'\b(advanced|expert|in[- ]depth|experienced|a lot of experience)\b', re.I), 'advanced'),
]
_ANY = re.compile(r"\b(any( level)?|all levels|doesn'?t matter|no preference|not sure|either|whatever|skip)\b", re.I)
_FREE = re.compile(r"\bfree\b|\bno cost\b|\bcosts? nothing\b|\bwithout paying\b|\bdon'?t want to pay\b", re.I)
_FREE_TIME = re.compile(r"\b(feel free|free (time|in|on|at|after|during|evenings?|mornings?|afternoons?|weekends?|days?))\b|\bi'?m free\b", re.I)
_NOT_FREE = re.compile(r"\b(paid (is|are) (fine|ok)|doesn'?t (have to|need to) be free|not just free)\b", re.I)
_OFFLINE = re.compile(r'\b(offline|download(able|ed)?|without (the )?internet|no internet)\b', re.I)
_NOT_OFFLINE = re.compile(r"\b(online is fine|doesn'?t (have to|need to) be offline|don'?t need offline)\b", re.I)
_POPULAR = re.compile(r'\b(most popular|popular|most students|most enrolled)\b', re.I)
_TOP_RATED = re.compile(r'\b(top[- ]rated|best[- ]rated|highest[- ]rated|best reviews)\b', re.I)
_DURATION = [
    (re.compile(r'\b(short(est)?|quick(est)?|fast|a few weeks|a month|(under|less than|within) (a|one) month|(3|4|three|four) weeks?)\b', re.I), 'short'),
    (re.compile(r'\b(1|one|2|two)[- ]?(to|-)?\s?(2|two)? months?|6 weeks|8 weeks|six weeks|eight weeks|medium\b', re.I), 'medium'),
    (re.compile(r'\b(long(er)?|in[- ]depth|thorough|(3|three|several) months?|10 weeks|12 weeks|a term)\b', re.I), 'long'),
]
_REPLACE = re.compile(r"\b(actually|instead|rather|change (it|that|to)|switch(ing)? to|not .{1,20} but|forget)\b", re.I)
_FLEX = re.compile(r'\b(about|around|roughly|approx\w*|-?ish|flexible|more or less|give or take|ideally)\b', re.I)
_HARD = re.compile(r"\b(max(imum)?|at most|no more than|up to|under|below|less than|limit|can'?t (go|pay|spend) (over|above|more)|strict(ly)?|can stretch to|stretch to)\b", re.I)
_STOP = set('''want would like learn learning study studying course courses about some something with that this
please help find need visual auditory hands kinesthetic reading writing videos diagrams practical practice style
beginner beginners advanced intermediate free cheap budget rupees under around about maybe really also from into
lessons lesson class classes good best online offline know understand teach show me my the and for'''.split())
_MONEY_NUM = re.compile(r'(?:rs\.?|mur|rupees?)?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:k\b)?', re.I)


# ------------------------------------------------------------------------------------------- state

def empty_prefs():
    return {'difficulty': None, 'free_only': False, 'offline': False, 'duration': None, 'edu_level': None}


def empty_content():
    return {'category': None, 'subject_label': None, 'concepts': [], 'objectives': [], 'terms': []}


def clean_state(state):
    s = dict(state or {})
    prefs = dict(empty_prefs(), **{k: v for k, v in (s.get('prefs') or {}).items() if k in empty_prefs()})
    if prefs['difficulty'] not in DIFFICULTIES + ['any']:
        prefs['difficulty'] = None
    content = dict(empty_content(), **{k: v for k, v in (s.get('content') or {}).items() if k in empty_content()})
    content['concepts'] = [k for k in content['concepts'] if k in CONCEPT]
    content['objectives'] = [k for k in content['objectives'] if k in OBJECTIVES]
    asked = {'area': False, 'style': False, 'difficulty': False, 'budget': False, 'duration': False, 'edu_level': False}
    asked.update({k: bool(v) for k, v in (s.get('asked') or {}).items() if k in asked})
    style = s.get('style') if s.get('style') in STYLES + ['any'] else None
    budget = s.get('budget') if isinstance(s.get('budget'), dict) else None
    return {
        'kind': 'courses', 'content': content, 'style': style,
        'style_source': s.get('style_source') if style else None,
        'prefs': prefs, 'budget': budget, 'asked': asked,
        'awaiting': s.get('awaiting'), 'last_question_field': s.get('last_question_field'),
        'allow_above_budget': bool(s.get('allow_above_budget')),
        'sort_by': s.get('sort_by') if s.get('sort_by') in ('price', 'popular', 'rating', 'short') else None,
        'budget_declined': bool(s.get('budget_declined')), 'budget_unusable': s.get('budget_unusable'),
        'matched_once': bool(s.get('matched_once')), 'turns': int(s.get('turns') or 0),
        'last_results': list(s.get('last_results') or [])[:20],
    }


def is_course_state(state):
    return isinstance(state, dict) and state.get('kind') == 'courses'


def money(amount):
    a = float(amount or 0)
    return 'Free' if a == 0 else f'Rs {a:,.0f}'


def _a(word):
    return ('an ' if word[:1].lower() in 'aeiou' else 'a ') + word


def _plural(n, one, many=None):
    return one if n == 1 else (many or one + 's')


def _join(items, word='and'):
    items = list(items)
    return items[0] if len(items) == 1 else ', '.join(items[:-1]) + f' {word} ' + items[-1] if items else ''


def content_known(state):
    c = state['content']
    return bool(c['category'] or c['concepts'] or c['terms'])


def describe_content(state):
    """'Python and data analysis' / 'maths (exam preparation)' / 'Technology'."""
    c = state['content']
    if c['concepts']:
        text = _join([CONCEPT[k]['label'] for k in c['concepts']])
    elif c['terms']:
        text = _join(c['terms'])
    else:
        text = c['subject_label'] or (c['category'] or 'courses')
    if c['objectives']:
        text += ' (' + ', '.join(OBJECTIVES[o][0] for o in c['objectives']) + ')'
    return text


def public_profile(req, state):
    """Chips above the chat: what the assistant has understood."""
    state = clean_state(state)
    c, p = state['content'], state['prefs']
    chips = [CONCEPT[k]['label'][:1].upper() + CONCEPT[k]['label'][1:] for k in c['concepts']] or \
            [t.title() for t in c['terms']] or ([c['subject_label'].title()] if c['subject_label'] else [])
    chips += [OBJECTIVES[o][0].capitalize() for o in c['objectives']]
    if state['style'] in STYLES:
        chips.append(STYLE_SHORT[state['style']] + ' learner')
    if p['difficulty'] in DIFFICULTIES:
        chips.append(p['difficulty'].title())
    if p['free_only']:
        chips.append('Free only')
    elif state['budget'] and not state.get('budget_unusable'):
        b = state['budget']
        chips.append(('Around ' if b['flexible'] else 'Up to ') + money(b['amount']))
    if p['offline']:
        chips.append('Offline access')
    if p['duration']:
        chips.append({'short': 'Short courses', 'medium': '1–2 months', 'long': 'Longer courses'}[p['duration']])
    return {'chips': chips, 'subjects': req.get('subjects') or [], 'difficulty': p['difficulty'],
            'learning_style': state['style'], 'max_price': (state['budget'] or {}).get('amount'),
            'free_only': p['free_only'], 'offline': p['offline']}


# ---------------------------------------------------------------------------------------- reading

def read_content(text, extraction):
    """Content in this message: (category, subject_label, concepts, objectives, unknown terms)."""
    t = text or ''
    concepts = []
    for k, c in CONCEPT.items():
        if c['user'].search(t) and k not in concepts:
            concepts.append(k)
    for topic in extraction.get('topics') or []:          # the interpreter's topics, mapped to concepts
        hit = [k for k, c in CONCEPT.items() if c['user'].search(topic)]
        for k in hit:
            if k not in concepts:
                concepts.append(k)
    # "data" only means data analysis when it isn't part of "data structures"
    if 'data' in concepts and 'algorithms' in concepts and not re.search(r'data (analysis|analytics|science)', t, re.I):
        concepts.remove('data')
    for narrow, broad in _NARROWER.items():
        if narrow in concepts and broad in concepts:
            concepts.remove(broad)
    terms = [x.lower() for x in (extraction.get('topics') or [])
             if not any(c['user'].search(x) for c in CONCEPT.values()) and len(x) > 2]
    category, label = None, None
    for rx, cat, lab in _BROAD:
        if rx.search(t):
            category, label = cat, lab
            break
    if not category:
        for s in extraction.get('subjects') or []:
            if s in SUBJECT_CATEGORY:
                category, label = SUBJECT_CATEGORY[s], s
                break
    if concepts and not category:
        category = CONCEPT[concepts[0]]['category']
    objectives = [k for k, (_, rx, _) in OBJECTIVES.items() if rx.search(t)]
    if 'Prepare for exams' in (extraction.get('goals') or []) and 'exam' not in objectives:
        objectives.append('exam')
    return category, label, concepts, objectives, terms


def read_style(text, last_field, extraction):
    """'visual' / 'auditory' / 'reading' / 'kinesthetic' / 'any' / None."""
    t = text or ''
    if last_field == 'style':
        hits = [s for s, rx in _STYLE_ANSWER if rx.search(t)]
        if len(hits) == 1:
            return hits[0]
        if not hits and _STYLE_ANY.search(t):
            return 'any'
        if len(hits) > 1:
            return hits[0]
    for s, rx in _STYLE_STATED:
        if rx.search(t):
            return s
    ls = (extraction.get('learning_style') or '').lower()
    return {'visual': 'visual', 'auditory': 'auditory', 'kinesthetic': 'kinesthetic', 'hands-on': 'kinesthetic',
            'reading': 'reading', 'reading/writing': 'reading'}.get(ls)


def read_prefs(text, last_field):
    low = (text or '').lower()
    out = {}
    for rx, value in _DIFF_RE:
        if rx.search(low):
            out['difficulty'] = value
            break
    if 'difficulty' not in out and last_field == 'difficulty' and _ANY.search(low):
        out['difficulty'] = 'any'
    if _NOT_FREE.search(low):
        out['free_only'] = False
    elif _FREE.search(low) and not _FREE_TIME.search(low):
        out['free_only'] = True
    if _NOT_OFFLINE.search(low):
        out['offline'] = False
    elif _OFFLINE.search(low):
        out['offline'] = True
    for rx, value in _DURATION:
        if rx.search(low) and (last_field == 'duration' or re.search(r'course|week|month|long|short|quick', low)):
            out['duration'] = value
            break
    if 'duration' not in out and last_field == 'duration' and _ANY.search(low):
        out['duration'] = 'any'
    return out


def read_budget(text, req, last_field):
    """{'amount', 'flexible', 'currency'} / {'declined': True} / {}. A maximum ('up to', 'under', 'my limit')
    and a flexible budget ('around', 'about') are kept apart; 'around 500, can stretch to 800' -> max 800."""
    parsed = cm.parse_budget(text, req, {}, awaiting_budget=(last_field in ('budget', 'currency')))
    if parsed.get('declined'):
        return {'declined': True}
    if parsed.get('max_rate') is None:
        return {}
    amounts = [float(m.group(1).replace(',', '')) for m in _MONEY_NUM.finditer(text or '')
               if m.group(1) and float(m.group(1).replace(',', '')) >= 10]
    flexible = bool(_FLEX.search(text or '')) and not _HARD.search(text or '')
    amount = parsed['max_rate']
    if re.search(r'stretch|up to|max', text or '', re.I) and len(amounts) >= 2:
        amount, flexible = max(amounts), False
    return {'amount': amount, 'flexible': flexible, 'currency': parsed.get('currency')}


# ------------------------------------------------------------------------------------- course data

def _course_text(c):
    return ' '.join([c.get('title') or '', c.get('description') or ''] + list(c.get('sections') or []))


def course_styles(c):
    """Learning styles a course is taught in, read from its own title and description."""
    text = f"{c.get('title') or ''} {c.get('description') or ''}"
    for s, rx in _STYLE_COURSE:
        if s == 'mixed' and rx.search(text):
            return ['mixed']
    first = (c.get('description') or '').split('.')[0]     # "Visual learning style." states it outright
    for s, rx in _STYLE_COURSE[1:]:
        if rx.search(first) and 'learning style' in first.lower():
            return [s]
    return [s for s, rx in _STYLE_COURSE[1:] if rx.search(text)]


def style_fit(c, style):
    """(fit 0..1, label) for the learner's style."""
    have = course_styles(c)
    if style not in STYLES:
        return 1.0, None
    if 'mixed' in have:
        return 0.75, 'mixed'
    if style in have:
        return (1.0, 'match') if len(have) == 1 else (0.85, 'match')
    if not have:
        return 0.5, 'unknown'
    return 0.2, 'other'


def content_fit(c, state):
    """(fit 0..1, tier, covered concept keys, missing concept keys). Tier: 'full' covers every requested
    topic; 'partial' covers some; 'subject' (no topic requested) is in the requested subject; None = unrelated."""
    content = state['content']
    text = _course_text(c)
    cat = (c.get('category') or '').strip()
    wanted = content['concepts']
    if wanted:
        covered = [k for k in wanted if CONCEPT[k]['course'].search(text)]
        missing = [k for k in wanted if k not in covered]
        if not covered:
            return 0.0, None, [], missing
        # a covered topic only counts inside its own subject (Business *English* is not business studies)
        same = [k for k in covered if CONCEPT[k]['category'] == cat or CONCEPT[k]['category'] is None]
        if not same:
            return 0.0, None, [], missing
        fit = len(covered) / len(wanted)
        return (1.0 if not missing else 0.45 + 0.3 * fit), ('full' if not missing else 'partial'), covered, missing
    if content['terms']:
        hits = [t for t in content['terms'] if re.search(re.escape(t), text, re.I)]
        if hits:
            return (1.0 if len(hits) == len(content['terms']) else 0.7), 'full' if len(hits) == len(content['terms']) else 'partial', [], []
        return 0.0, None, [], []
    if content['category'] and cat == content['category']:
        return 0.8, 'subject', [], []
    return 0.0, None, [], []


def _duration_weeks(c):
    m = re.search(r'(\d+(?:\.\d+)?)\s*(week|wk|month|day|hour|hr)', (c.get('duration') or '').lower())
    if not m:
        return None
    n, unit = float(m.group(1)), m.group(2)
    return n * {'week': 1, 'wk': 1, 'month': 4.3, 'day': 1 / 7, 'hour': 1 / 40, 'hr': 1 / 40}[unit]


def _duration_ok(c, pref):
    w = _duration_weeks(c)
    if pref not in ('short', 'medium', 'long') or w is None:
        return None
    return {'short': w <= 5, 'medium': 5 <= w <= 9, 'long': w >= 8}[pref]


def search(courses, state):
    """Rank real courses by content (60%), learning style (30%) and refinements (10%).
    Returns (results, info): every result has the fit details used for grouping and explanations."""
    prefs, content = state['prefs'], state['content']
    diff = prefs['difficulty'] if prefs['difficulty'] in DIFFICULTIES else None
    edu = prefs['edu_level']
    info = {'blocked': {'free': 0, 'offline': 0}, 'enrolled': [], 'relevant': 0}
    seen, out = set(), []
    for c in courses:
        if c['id'] in seen:
            continue
        seen.add(c['id'])
        cfit, tier, covered, missing = content_fit(c, state)
        if not tier:
            continue
        info['relevant'] += 1
        price = float(c.get('price') or 0)
        if prefs['free_only'] and price > 0:
            info['blocked']['free'] += 1
            continue
        if prefs['offline'] and not c.get('offline_available'):
            info['blocked']['offline'] += 1
            continue
        if c.get('enrolled'):
            info['enrolled'].append(c)
            continue
        sfit, slabel = style_fit(c, state['style'])
        level = (c.get('level') or '').strip().lower()
        refine = []
        if diff:
            refine.append(1.0 if level == diff else 0.6 if not level else
                          0.4 if abs(DIFFICULTIES.index(level) - DIFFICULTIES.index(diff)) == 1 else 0.0)
        if edu and edu in EDU_TO_DIFFICULTY and EDU_TO_DIFFICULTY[edu]:
            kw = EDU_LEVEL_WORDS.get(edu)
            refine.append(1.0 if (kw and kw.search(_course_text(c))) else 0.8 if level in EDU_TO_DIFFICULTY[edu] else 0.3)
        d_ok = _duration_ok(c, prefs['duration'])
        if d_ok is not None:
            refine.append(1.0 if d_ok else 0.3)
        obj_hits = [o for o in content['objectives'] if OBJECTIVES[o][2].search(_course_text(c))]
        if content['objectives']:          # the objective is part of the content asked for
            cfit *= 0.75 + 0.25 * len(obj_hits) / len(content['objectives'])
        rfit = sum(refine) / len(refine) if refine else 1.0
        score = round(100 * (0.6 * cfit + 0.3 * sfit + 0.1 * rfit))
        out.append({**c, 'price': price, 'match_score': max(1, min(100, score)),
                    'breakdown': {'content': round(cfit * 100), 'learning_style': round(sfit * 100),
                                  'refinements': round(rfit * 100)},
                    'tier': tier, 'covered': covered, 'missing': missing, 'style_fit': slabel,
                    'styles': course_styles(c), 'level_match': (level == diff) if diff else None,
                    'objective_hits': obj_hits, 'duration_ok': d_ok})
    return sort_courses(out, state.get('sort_by')), info


def sort_courses(items, sort_by):
    tie = lambda c: (-c['match_score'], -(c.get('rating') or 0), c['id'])
    if sort_by == 'price':
        return sorted(items, key=lambda c: (c['price'],) + tie(c))
    if sort_by == 'popular':
        return sorted(items, key=lambda c: (-(c.get('total_students') or 0),) + tie(c))
    if sort_by == 'rating':
        return sorted(items, key=lambda c: (-(c.get('rating') or 0),) + tie(c))
    if sort_by == 'short':
        return sorted(items, key=lambda c: ((_duration_weeks(c) or 999),) + tie(c))
    return sorted(items, key=tie)


def why_points(c, state, limit=3):
    """Up to three short reasons, from the course's own data and what the learner asked for."""
    pts = []
    if c.get('covered'):
        pts.append('Covers ' + _join([CONCEPT[k]['label'] for k in c['covered']]))
    elif c.get('tier') == 'subject':
        pts.append(f"{c.get('category')} course")
    if c.get('missing'):
        pts.append("Doesn't cover " + _join([CONCEPT[k]['label'] for k in c['missing']], 'or'))
    if state['style'] in STYLES:
        fit = c.get('style_fit')
        if fit == 'match':
            pts.append(f"Taught in {_a(STYLE_LABEL[state['style']])} style, as you prefer")
        elif fit == 'mixed':
            pts.append(f"Mixes styles, including {STYLE_SHORT[state['style']].lower()}")
        elif fit == 'other' and c.get('styles'):
            pts.append(f"Taught in {_a(STYLE_LABEL[c['styles'][0]])} style, not {STYLE_SHORT[state['style']].lower()}")
    for o in c.get('objective_hits') or []:
        pts.append({'exam': 'Focused on exam preparation', 'kids': 'Made for young learners',
                    'career': 'Useful for work'}.get(o, OBJECTIVES[o][0].capitalize()))
    level = (c.get('level') or '').strip()
    if state['prefs']['difficulty'] in DIFFICULTIES:
        if c.get('level_match'):
            pts.append(f'{level.title()} level, as you asked')
        elif level:
            pts.append(f'{level.title()} level, not {state["prefs"]["difficulty"]}')
    b = _budget(state)
    if state['prefs']['free_only'] and c['price'] == 0:
        pts.append('Free')
    elif b:
        if c['price'] <= b['amount']:
            pts.append(f"{money(c['price'])}, within your budget")
        else:
            pts.append(f"{money(c['price'])}, above your {money(b['amount'])} budget")
    if c.get('duration_ok') is True:
        pts.append(f"Takes {c['duration']}")
    if state['prefs']['offline'] and c.get('offline_available'):
        pts.append('Available offline')
    out = []
    for p in pts:
        if p not in out:
            out.append(p)
    return out[:limit] or ['Matches what you asked for']


def _budget(state):
    """The usable budget in rupees, or None. Budgets in another currency are never converted."""
    if state['prefs']['free_only']:
        return {'amount': 0.0, 'flexible': False}
    b = state.get('budget')
    if not b or state.get('budget_unusable') or b.get('currency') not in (None, 'MUR'):
        return None
    return b


# --------------------------------------------------------------------------------------- questions

def _areas(catalogue, category):
    """Topics that real published courses in this subject cover, most common first."""
    counts = {}
    for c in catalogue:
        if (c.get('category') or '') != category:
            continue
        text = _course_text(c)
        for k, con in CONCEPT.items():
            if con['category'] == category and con['course'].search(text):
                counts[k] = counts.get(k, 0) + 1
    return sorted(counts, key=lambda k: -counts[k])


def stage_one_question(req, state, catalogue, student_style):
    """Stage 1 (understand): the one thing still needed before recommending, or None."""
    content = state['content']
    if not content_known(state):
        cats = sorted({c.get('category') for c in catalogue if c.get('category')},
                      key=lambda x: CATEGORIES.index(x) if x in CATEGORIES else 99)
        return {'field': 'content', 'text': 'What would you like to learn? It can be a subject, a specific topic, '
                                            'or something you want to achieve.',
                'options': (cats or QUICK_START)[:4]}
    if (not content['concepts'] and not content['terms'] and not content['objectives'] and content['category']
            and not state['asked']['area']):
        pool = [c for c in catalogue if (c.get('category') or '') == content['category']]
        areas = _areas(catalogue, content['category'])
        if len(pool) > AREA_QUESTION_MIN and len(areas) >= AREA_QUESTION_AREAS:
            labels = [CONCEPT[k]['label'] for k in areas[:4]]
            subject = content['subject_label'] or content['category'].lower()
            return {'field': 'area',
                    'text': f"What area of {subject} interests you most? For example {_join(labels[:3], 'or')}, or something else?",
                    'options': [l[:1].upper() + l[1:] for l in labels] + ['Not sure, show me a mix']}
    if state['style'] is None and not student_style and not state['asked']['style']:
        return {'field': 'style',
                'text': 'How do you like to learn? Watching diagrams and videos (visual), listening and discussing '
                        '(auditory), reading and writing notes, or hands-on practice?',
                'options': ['Visual', 'Listening', 'Reading & writing', 'Hands-on', 'No preference']}
    b = state.get('budget')
    if b and not b.get('currency') and not state['prefs']['free_only']:
        return {'field': 'currency', 'text': f"Is your budget of {b['amount']:,.0f} in rupees (Rs)? Course prices on "
                                             'EduConnect are listed in rupees.', 'options': ['Yes, rupees', 'Another currency']}
    return None


def refinement_question(state, n_shown):
    """Stage 2 (refine): one optional question after results, each asked at most once."""
    p, a = state['prefs'], state['asked']
    if n_shown > 1 and p['difficulty'] is None and not a['difficulty']:
        return {'field': 'difficulty', 'text': 'Are you a beginner, or do you already have some experience?',
                'options': ['Beginner', 'Some experience', 'Advanced', 'Skip']}
    if not a['budget'] and not state.get('budget') and not state.get('budget_declined') and not p['free_only']:
        return {'field': 'budget', 'text': "Do you have a budget in mind? Tell me a maximum, or roughly what you'd like to spend.",
                'options': ['Free only', 'Up to Rs 500', 'Around Rs 800', 'No budget']}
    if n_shown > 1 and p['duration'] is None and not a['duration']:
        return {'field': 'duration', 'text': 'Do you have a preferred course length?',
                'options': ['A few weeks', '1–2 months', 'Longer, in depth', 'Skip']}
    if n_shown > 1 and p['edu_level'] is None and not a['edu_level']:
        return {'field': 'edu_level', 'text': 'What is your current education level?',
                'options': ['Primary', 'Secondary', 'A-level', 'University', 'Adult learner']}
    return None


# ----------------------------------------------------------------------------------------- the turn

def _search_key(state):
    keep = ('content', 'style', 'prefs', 'budget', 'allow_above_budget', 'sort_by', 'budget_unusable')
    return repr([state.get(k) for k in keep])


def process_turn(message, requirements, state, *, interpret, load_courses, student_style=None):
    """One learner message in, assistant messages out (same result shape as chat_matcher.process_turn).

    interpret(message, requirements, last_question_field) -> (extraction, source)   # the Groq interpreter
    load_courses() -> published courses (real rows) with an 'enrolled' flag and their section titles
    student_style  -> the learning style from the learner's EduConnect survey, if any
    """
    state = clean_state(state)
    req = apm.clean_requirements(requirements)
    old_state = clean_state(state)
    text = (message or '').strip()
    state['turns'] += 1
    opener = cm.OPENERS[(state['turns'] - 1) % len(cm.OPENERS)]
    last = state['last_results']
    it = cm.detect_intents(text, {'awaiting': state['awaiting']}, [{'name': ''} for _ in last])
    low = text.lower()
    for i, r in enumerate(last):            # a course named in full ("why Algebra Basics?")
        if r.get('title') and len(r['title']) > 3 and r['title'].split(':')[0].lower() in low:
            it['tutor_index'] = i
            break
    student_style = student_style if student_style in STYLES else None
    result = {'messages': [], 'matching_triggered': False, 'requirements_updated': False, 'changes': [],
              'interpretation_source': 'none', 'new_conversation': False, 'diagnostics': None}

    def say(kind, body, **payload):
        result['messages'].append({'role': 'assistant', 'kind': kind, 'text': body, 'payload': payload})

    if it['new_chat']:
        result['new_conversation'] = True
        return _finish(result, req, state)

    catalogue = None

    def courses():
        nonlocal catalogue
        if catalogue is None:
            catalogue = load_courses()
        return catalogue

    awaiting = state['awaiting']
    if awaiting == 'above_budget_offer' and it['yes']:
        state['allow_above_budget'], state['awaiting'] = True, None
        return _search_and_reply(result, say, state, courses(), lead='Sure, here they are, including courses above your budget.')
    if awaiting == 'above_budget_offer' and it['no']:
        state['awaiting'] = None
        say('message', "No problem, I'll keep to your budget. Tell me if you'd like to change anything.",
            quick_replies=_result_quick_replies(state))
        return _finish(result, req, state)
    if awaiting == 'explain_offer' and it['yes']:
        state['awaiting'] = None
        return _explain_reply(result, say, req, state, courses(), None)
    if awaiting == 'explain_offer' and it['no']:
        state['awaiting'] = None
        say('message', 'Okay. Tell me if you want to refine the results, for example your level or budget.',
            quick_replies=_result_quick_replies(state))
        return _finish(result, req, state)
    if it['explain'] and not it['yes'] and last:
        return _explain_reply(result, say, req, state, courses(), it['tutor_index'])

    # ----- understand the message (Groq interpreter + course vocabulary) ----------------------------
    last_field = state['last_question_field']
    extraction, source = interpret(text, req, last_field) if text else ({}, 'none')
    result['interpretation_source'] = source
    extraction = dict(extraction or {})
    if last_field in state['asked']:
        state['asked'][last_field] = True
    changes = []

    # content: a new subject starts a new content search; same subject adds or replaces topics
    category, label, concepts, objectives, terms = read_content(text, extraction)
    content = state['content']
    if last_field == 'area' and not concepts and _ANY.search(low) or (last_field == 'area' and 'mix' in low):
        changes.append('area: any')
    replace = bool(_REPLACE.search(text))
    if category and content['category'] and category != content['category']:
        state['content'] = content = empty_content()
        state['last_results'] = []
        replace = True
        changes.append('new subject')
    if category and (not content['category'] or replace):
        content['category'], content['subject_label'] = category, label or content['subject_label'] or category.lower()
        if not concepts and not old_state['content']['category']:
            changes.append('topic')
    if concepts:
        new = concepts if replace else content['concepts'] + [k for k in concepts if k not in content['concepts']]
        for narrow, broad in _NARROWER.items():
            if narrow in new and broad in new:
                new.remove(broad)
        if new != content['concepts']:
            content['concepts'] = new
            changes.append('topic')
    if (not concepts and not terms and not category and not content_known(state) and last_field in (None, 'content')
            and not read_style(text, None, {})):
        # an unknown topic ("astrology") is kept as words to look for, so the learner gets an honest answer
        terms = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'-]{3,}", text) if w.lower() not in _STOP][:3]
    if terms and not concepts:
        content['terms'] = terms if replace else content['terms'] + [t for t in terms if t not in content['terms']]
        changes.append('topic')
    for o in objectives:
        if o not in content['objectives']:
            content['objectives'].append(o)
            changes.append('goal')
    if extraction.get('level') in EDU_TO_DIFFICULTY and state['prefs']['edu_level'] != extraction['level']:
        state['prefs']['edu_level'] = extraction['level']
        changes.append('education level')
    if last_field == 'edu_level' and re.search(r'\badult', low):
        state['prefs']['edu_level'] = 'adult'
        changes.append('education level')

    # learning style (said in the chat beats the survey)
    style = read_style(text, last_field, extraction)
    if style and style != state['style']:
        state['style'], state['style_source'] = style, 'chat'
        changes.append('learning style')

    # budget: maximum vs flexible
    bud = read_budget(text, req, last_field)
    if bud.get('declined'):
        state['budget_declined'], state['budget'] = True, None
        state['prefs']['free_only'] = False if 'free' not in low else state['prefs']['free_only']
    elif bud.get('amount') is not None:
        state['budget'] = {'amount': bud['amount'], 'flexible': bud['flexible'],
                           'currency': bud.get('currency') or (state['budget'] or {}).get('currency')}
        state['budget_declined'], state['budget_unusable'] = False, None
        state['asked']['budget'] = True
        changes.append('budget')
    if last_field == 'currency' and state['budget']:
        if re.search(r'\b(yes|yeah|yep|rupees?|rs|mur)\b', low):
            state['budget']['currency'] = 'MUR'
        elif re.search(r'\b(no|another|other|usd|eur|gbp|dollars?|euros?|pounds?)\b|[$€£]', low):
            found = next((apm.normalize_currency(tok) for tok in re.findall(r'[a-z]+|[$€£]', low)
                          if apm.normalize_currency(tok)), None)
            state['budget']['currency'] = found if found and found != 'MUR' else 'OTHER'
    if state['budget'] and state['budget'].get('currency') not in (None, 'MUR'):
        state['budget_unusable'] = state['budget']['currency']

    for k, v in read_prefs(text, last_field).items():
        if state['prefs'][k] != v:
            state['prefs'][k] = None if v == 'any' and k == 'duration' else v
            changes.append({'difficulty': 'level', 'free_only': 'free only', 'offline': 'offline access',
                            'duration': 'duration'}[k])
            if k == 'free_only' and v:
                state['asked']['budget'] = True

    if it['cheaper']:
        state['sort_by'] = 'price'
    elif _POPULAR.search(text):
        state['sort_by'] = 'popular'
    elif _TOP_RATED.search(text):
        state['sort_by'] = 'rating'
    result['changes'] = changes
    result['requirements_updated'] = bool(changes)

    # keep the interpreter's view in the stored requirements (subjects/topics/budget) for compatibility
    req = apm.merge_requirements(req, {k: v for k, v in extraction.items() if k in ('subjects', 'topics', 'goals')})
    if state['budget']:
        req['max_rate'], req['currency'] = state['budget']['amount'], state['budget'].get('currency')

    # ----- Stage 1: understand -----------------------------------------------------------------------
    used_survey_style = False
    q = stage_one_question(req, state, courses(), student_style)
    if q and q['field'] == 'area' and 'area: any' in changes:
        q = stage_one_question(req, dict(state, asked=dict(state['asked'], area=True)), courses(), student_style)
    if q:
        state['last_question_field'] = q['field']
        state['asked'][q['field']] = True if q['field'] in state['asked'] else False
        say('clarification', ' '.join(x for x in (_ack(opener, state, changes), q['text']) if x),
            field=q['field'], options=q.get('options') or [], changes=changes)
        return _finish(result, req, state)
    if state['style'] is None and student_style:
        state['style'], state['style_source'] = student_style, 'survey'
        used_survey_style = True

    # ----- Stage 2: recommend, then refine -----------------------------------------------------------
    answered_refinement = last_field in ('difficulty', 'budget', 'duration', 'edu_level') and bool(_ANY.search(low) or it['no'])
    state['last_question_field'] = None
    if state['matched_once'] and not it['go'] and _search_key(state) == _search_key(old_state):
        known = bool(read_style(text, None, extraction) or read_content(text, extraction)[0] or read_prefs(text, None))
        return _unchanged_reply(result, say, req, state, it, answered_refinement, known)
    lead = opener if not old_state['matched_once'] else _ack(opener, state, changes)
    if used_survey_style:
        lead += f" I've used the {STYLE_LABEL[student_style]} learning style from your survey; tell me if you'd prefer another."
    return _search_and_reply(result, say, state, courses(), lead=lead if text else '', req=req)


def _ack(opener, state, changes):
    if not changes:
        return opener
    c, noted = state['content'], []
    if {'topic', 'new subject'} & set(changes) or (c['category'] and 'area: any' not in changes and not noted):
        noted.append(describe_content(state))
    if 'learning style' in changes and state['style'] in STYLES:
        noted.append(f"{STYLE_LABEL[state['style']]} learning")
    elif 'learning style' in changes and state['style'] == 'any':
        noted.append('any learning style')
    if 'level' in changes and state['prefs']['difficulty']:
        noted.append('any level' if state['prefs']['difficulty'] == 'any' else f"{state['prefs']['difficulty']} level")
    if 'education level' in changes and state['prefs']['edu_level']:
        noted.append(f"{state['prefs']['edu_level']} education level")
    if 'budget' in changes and state['budget']:
        b = state['budget']
        noted.append(('around ' if b['flexible'] else 'up to ') + (money(b['amount']) if b.get('currency') == 'MUR'
                                                                    else f"{b['amount']:,.0f}"))
    if 'free only' in changes:
        noted.append('free courses only' if state['prefs']['free_only'] else 'paid courses included')
    if 'offline access' in changes:
        noted.append('offline access' if state['prefs']['offline'] else 'online courses included')
    if 'duration' in changes and state['prefs']['duration']:
        noted.append({'short': 'short courses', 'medium': '1–2 month courses', 'long': 'longer courses'}[state['prefs']['duration']])
    noted = [n for i, n in enumerate(noted) if n and n not in noted[:i]]
    return f"{opener} I've noted: " + '; '.join(noted) + '.' if noted else opener


def _search_and_reply(result, say, state, catalogue, lead='', req=None):
    result['matching_triggered'] = True
    ranked, info = search(catalogue, state)
    prefs = state['prefs']
    notes = []

    # content tiers: courses that cover everything first; partial ones only as "closest" matches
    primary = [c for c in ranked if c['tier'] in ('full', 'subject')]
    closest = [c for c in ranked if c['tier'] == 'partial']

    # experience level: respected when such courses exist, relaxed with a note when none do
    diff = prefs['difficulty'] if prefs['difficulty'] in DIFFICULTIES else None
    if diff and primary:
        at_level = [c for c in primary if c['level_match'] or not (c.get('level') or '').strip()]
        if at_level:
            primary = at_level
        else:
            notes.append(f"There's no {diff} course for this yet, so these are at other levels.")
    if diff and closest:
        closest = [c for c in closest if c['level_match'] or not (c.get('level') or '').strip()] or closest

    # budget: maximum (hard, with labelled alternatives) vs flexible (up to +25% in the main list)
    b = _budget(state)
    near, further = [], []
    if b is not None:
        limit = b['amount'] * (1 + FLEX_MARGIN) if b['flexible'] else b['amount']
        over = sort_courses([c for c in primary if c['price'] > limit], 'price')
        primary = [c for c in primary if c['price'] <= limit]
        closest = [c for c in closest if c['price'] <= limit]
        if prefs['free_only']:
            further = []
        elif state['allow_above_budget']:
            near = over
        else:
            near = [c for c in over if c['price'] <= max(limit * (1 + ALT_MARGIN), limit + 1)]
            further = [c for c in over if c not in near]

    primary = primary[:MAX_RESULTS]
    closest = closest[:MAX_CLOSEST] if len(primary) < 3 else []
    near = near[:MAX_ALTERNATIVES]
    shown_ids = set()
    groups = []

    def add(key, title, subtitle, items):
        items = [c for c in items if c['id'] not in shown_ids]       # never the same course twice
        for c in items:
            shown_ids.add(c['id'])
            c['why'] = why_points(c, state)
        if items:
            groups.append({'key': key, 'title': title, 'subtitle': subtitle, 'matches': [_card(c) for c in items]})
        return items

    budget_title = 'Within your budget' if b is not None and not prefs['free_only'] else 'Recommended courses'
    primary = add('within', budget_title, '', primary)
    if closest:
        closest = add('closest', 'Closest matches',
                      'Each covers part of what you asked for; no course covers all of it', closest)
    if near:
        near = add('alternatives', 'Alternative options',
                   (f"Above your {money(b['amount'])} budget" if state['allow_above_budget']
                    else f"Slightly above your {money(b['amount'])} budget"), near)

    shown = primary + closest + near
    state['matched_once'] = True
    state['last_results'] = [{'course_id': c['id'], 'title': c['title']} for c in shown]
    what = describe_content(state)
    style = state['style']
    n = len(primary)
    question, quick = None, []
    state['awaiting'] = None

    if primary:
        body = f"I found {n} {_plural(n, 'course')} for {what}"
        if prefs['free_only']:
            body += ' that ' + _plural(n, 'is', 'are') + ' free'
        elif b is not None:
            body += (f" around your {money(b['amount'])} budget" if b['flexible'] else f" within your {money(b['amount'])} budget")
        body += '.'
        if style in STYLES:
            in_style = sum(1 for c in primary if c['style_fit'] == 'match')
            mixed = sum(1 for c in primary if c['style_fit'] == 'mixed')
            if in_style:
                body += (f" {in_style} {_plural(in_style, 'is', 'are')} taught in {_a(STYLE_LABEL[style])} style"
                         + (f" and {mixed} {_plural(mixed, 'mixes', 'mix')} styles." if mixed else '.'))
            elif mixed:
                body += f" None is taught only in {_a(STYLE_LABEL[style])} style; {mixed} {_plural(mixed, 'mixes', 'mix')} styles including it."
            else:
                body += (f" {_plural(n, 'It isn', 'None of them is')}{'' if n > 1 else "'t"} taught in {_a(STYLE_LABEL[style])} style, "
                         f"but {_plural(n, 'it is the best match', 'they are the best matches')} by content.")
        if b is not None and b['flexible'] and any(c['price'] > b['amount'] for c in primary):
            body += ' As your budget is flexible, I included courses a little above it and marked them.'
        if near:
            body += f" I've also listed {len(near)} just above your budget under Alternative options."
        if closest:
            body += f" I've added {len(closest)} partly relevant {_plural(len(closest), 'course')} under Closest matches."
    elif closest or near:
        parts = []
        if closest:
            parts.append(f"No course covers all of {what} yet. The closest {_plural(len(closest), 'is', 'are')} under "
                         "Closest matches; each card says which part it covers.")
        if near:
            parts.append(f"No course for {what} fits within your {money(b['amount'])} budget; "
                         f"{_plural(len(near), 'this one costs', 'these cost')} a little more and {_plural(len(near), 'is', 'are')} "
                         'under Alternative options.')
        body = ' '.join(parts)
    else:
        body = _no_match_text(state, info, catalogue, further)

    if state.get('budget_unusable') and not prefs['free_only']:
        notes.append(f"Course prices on EduConnect are in rupees and I can't convert your {state['budget_unusable'] if state['budget_unusable'] != 'OTHER' else ''} "
                     "budget, so I haven't filtered by price. Tell me a budget in rupees if you'd like.".replace('  ', ' '))
    body = ' '.join([body] + notes)
    if info['enrolled'] and shown:
        k = len(info['enrolled'])
        body += f" You're already enrolled in {k} matching {_plural(k, 'course')}, so I left {_plural(k, 'it', 'them')} out."

    if further and b is not None:
        k = len(further)
        body += ((f" There {_plural(k, 'is', 'are')} also {k} relevant {_plural(k, 'course')} from {money(further[0]['price'])}."
                  if shown else f" I did find {k} relevant {_plural(k, 'course')} from {money(further[0]['price'])}.")
                 + f" Would you like to see {_plural(k, 'it', 'them')}?")
        state['awaiting'] = 'above_budget_offer'
        quick = ['Yes, show them', 'No thanks']
    elif shown:
        question = refinement_question(state, len(shown))
        if question:
            state['asked'][question['field']] = True
            state['last_question_field'] = question['field']
            body += ' To narrow these down: ' + question['text'][0].lower() + question['text'][1:]
            quick = question['options']
        elif len(shown) > 1:
            body += ' Would you like me to compare them?'
            state['awaiting'] = 'explain_offer'
            quick = _result_quick_replies(state)
        else:
            quick = _result_quick_replies(state)
    else:
        quick = _relax_quick_replies(state, info)

    say('results' if shown else 'message', ' '.join(x for x in (lead, body) if x),
        groups=groups, status='ok' if shown else 'no_match', changes=result['changes'],
        counts={'within': len(primary), 'closest': len(closest), 'alternatives': len(near), 'further': len(further)},
        field=question['field'] if question else None, quick_replies=quick, search=what)
    return _finish(result, req or apm.empty_requirements(), state)


def _card(c):
    """Only real course data goes to the client (plus how it fits)."""
    keys = ('id', 'title', 'description', 'category', 'level', 'duration', 'price', 'rating', 'total_students',
            'offline_available', 'tutor_name', 'tutor_user_id', 'sections', 'match_score', 'breakdown', 'why')
    card = {k: c.get(k) for k in keys}
    card['learning_styles'] = [STYLE_SHORT[s] for s in c.get('styles') or []]
    card['sections'] = list(c.get('sections') or [])[:4]
    return card


def _no_match_text(state, info, catalogue, further):
    what = describe_content(state)
    b = _budget(state)
    if further and b is not None:
        return f"I couldn't find a course for {what} within your {money(b['amount'])} budget, or just above it."
    blocked = info['blocked']
    if info['relevant'] and blocked['free']:
        return f"There are courses for {what}, but none of them is free."
    if info['relevant'] and blocked['offline']:
        return f"There are courses for {what}, but none is available offline yet."
    if info['enrolled'] and info['relevant'] == len(info['enrolled']):
        k = len(info['enrolled'])
        return f"You're already enrolled in every course for {what} ({k}). Would you like to look at something else?"
    cat = state['content']['category']
    pool = [c for c in catalogue if cat and (c.get('category') or '') == cat]
    if pool:
        areas = [CONCEPT[k]['label'] for k in _areas(catalogue, cat)[:4]]
        return (f"I couldn't find a course that covers {what} yet, and I don't want to show you unrelated ones. "
                f"EduConnect has {len(pool)} {cat} {_plural(len(pool), 'course')}"
                + (f", covering {_join(areas)}" if areas else '') + '. Would one of those areas help, or would you like '
                'a tutor for one-to-one lessons instead?')
    return (f"I couldn't find a course for {what} on EduConnect yet. You could try a related subject, or find a tutor "
            'for one-to-one lessons instead.')


def _relax_quick_replies(state, info):
    q = []
    if info['blocked']['free']:
        q.append('Paid is fine')
    if info['blocked']['offline']:
        q.append('Online is fine')
    if _budget(state) is not None and not state['prefs']['free_only']:
        q.append('No budget')
    cat = state['content']['category']
    if cat:
        q.append(f'Show all {cat} courses')
    return q[:4]


def _result_quick_replies(state):
    q = []
    if state['sort_by'] != 'price':
        q.append('Show cheaper ones')
    if state['style'] not in STYLES:
        q.append('Hands-on courses')
    if not state['prefs']['offline']:
        q.append('Offline access')
    q.append('Compare them')
    return q[:4]


def _unchanged_reply(result, say, req, state, it, answered_refinement, text_known=False):
    parts = []
    if it.get('thanks'):
        parts.append("You're welcome!")
    elif answered_refinement:
        parts.append("No problem, I'll leave that open.")
    elif text_known:
        parts.append("That's already part of your search.")
    have = bool(state['last_results'])
    parts.append(('The courses above still fit it.' if text_known else 'Your search is the same, so the courses above are still the best matches.') if have
                 else 'Nothing has changed since my last search.')
    q = refinement_question(state, len(state['last_results']))
    if q:
        state['asked'][q['field']] = True
        state['last_question_field'] = q['field']
        parts.append(q['text'])
        say('clarification', ' '.join(parts), field=q['field'], options=q['options'], changes=[])
    else:
        parts.append('You can change the topic, learning style, level or budget' + (', or ask me to compare them.' if have else '.'))
        say('message', ' '.join(parts), quick_replies=_result_quick_replies(state) if have else [])
    return _finish(result, req, state)


def _explain_reply(result, say, req, state, catalogue, index):
    """Explain or compare the courses already shown, from their stored data only."""
    by_id = {c['id']: c for c in catalogue}
    shown = [by_id[r['course_id']] for r in state['last_results'] if r['course_id'] in by_id]
    if not shown:
        say('message', "I haven't shown any courses yet. Tell me what you'd like to learn first.")
        return _finish(result, req, state)
    ranked, _ = search(catalogue, dict(state, prefs=dict(state['prefs'], free_only=False, offline=False)))
    scored = {c['id']: c for c in ranked}
    if index is not None:
        if index >= len(shown):
            say('message', f"I only showed {len(shown)} {_plural(len(shown), 'course')}. Which one do you mean?")
            return _finish(result, req, state)
        c = scored.get(shown[index]['id'])
        if not c:
            say('message', f"{shown[index]['title']} no longer matches your search.")
            return _finish(result, req, state)
        pts = why_points(c, state, limit=6)
        say('message', f"{c['title']} by {c.get('tutor_name') or 'its tutor'}: " + '; '.join(pts) + '.',
            quick_replies=_result_quick_replies(state))
        return _finish(result, req, state)
    lines = []
    for i, c0 in enumerate(shown[:6], 1):
        c = scored.get(c0['id'], c0)
        bits = [money(c.get('price'))]
        if c.get('level'):
            bits.append(c['level'].title())
        if c.get('duration'):
            bits.append(c['duration'])
        styles = course_styles(c)
        if styles:
            bits.append('mixed styles' if styles[0] == 'mixed' else STYLE_SHORT[styles[0]].lower() + ' style')
        if c.get('offline_available'):
            bits.append('offline')
        lines.append(f"{i}. {c['title']}: " + ', '.join(bits))
    cheapest = min(shown, key=lambda c: float(c.get('price') or 0))
    say('message', 'Here is how they compare:\n' + '\n'.join(lines) + f"\nThe cheapest is {cheapest['title']}.",
        quick_replies=_result_quick_replies(state))
    return _finish(result, req, state)


def _finish(result, req, state):
    result['requirements'] = apm.clean_requirements(req)
    result['state'] = state
    return result