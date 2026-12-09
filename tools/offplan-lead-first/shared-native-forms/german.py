"""German display copy; field identities and wire values stay unchanged."""
from html import escape
from html.parser import HTMLParser

TEXT = {
    'Anfrage auf Englisch': 'Kaufpläne besprechen',
    'Das englische Anfrageformular finden Sie unten auf dieser Seite.': 'Das Anfrageformular finden Sie unten auf dieser Seite.',
    'Füllen Sie das englische Formular direkt auf dieser Seite aus.': 'Füllen Sie das Anfrageformular direkt auf dieser Seite aus.',
    'Entwurf zur Prüfung: Das Formular ist auf Englisch. Der Versand ist bis zur Freigabe der Website-Einrichtung deaktiviert.': 'Entwurf zur Prüfung: Der Versand ist bis zur Freigabe der Website-Einrichtung deaktiviert.',
    'Fields marked * are required. No minimum budget is imposed by this form.': 'Mit * gekennzeichnete Felder sind Pflichtfelder. Dieses Formular setzt kein Mindestbudget voraus.',
    'Full name *': 'Vollständiger Name *',
    'Phone number *': 'Telefonnummer *',
    'Use a number where the team can contact you.': 'Geben Sie eine Nummer an, unter der unser Team Sie erreichen kann.',
    'Country of residence *': 'Wohnsitzland *',
    'Email address': 'E-Mail-Adresse',
    'Preferred Dubai areas *': 'Bevorzugte Lagen in Dubai *',
    'Total purchase budget (AED) *': 'Gesamtes Kaufbudget (AED) *',
    'Your total property budget, not just a deposit. No minimum is assumed.': 'Ihr gesamtes Immobilienbudget, nicht nur die Anzahlung. Es wird kein Mindestbetrag vorausgesetzt.',
    'Property type *': 'Immobilientyp *',
    'Please select': 'Bitte auswählen',
    'Apartment': 'Wohnung',
    'Townhouse': 'Reihenhaus',
    'Other / to discuss': 'Sonstiges / zu besprechen',
    'When do you plan to buy? *': 'Wann möchten Sie kaufen? *',
    'Within 1 month': 'Innerhalb eines Monats',
    'In 1–3 months': 'In 1–3 Monaten',
    'In 3–6 months': 'In 3–6 Monaten',
    'More than 6 months / exploring': 'In mehr als 6 Monaten / erste Orientierung',
    'Additional preferences': 'Weitere Wünsche',
    'Funding position': 'Finanzierungsstand',
    'Cash / own funds': 'Eigenmittel',
    'Mortgage arranged': 'Immobilienfinanzierung gesichert',
    'Mortgage to be arranged': 'Immobilienfinanzierung noch zu klären',
    'To discuss': 'Zu besprechen',
    'Preferred handover / other requirements': 'Gewünschter Übergabetermin / weitere Anforderungen',
    'Leave this field empty': 'Dieses Feld bitte leer lassen',
    'Read the': 'Lesen Sie vor dem Absenden die',
    'privacy notice': 'Datenschutzhinweise (auf Englisch)',
    'before submitting.': '.',
    'I request contact from Black Swan Real Estate about this enquiry by phone, WhatsApp or email. *': 'Ich bitte Black Swan Real Estate, mich zu dieser Anfrage telefonisch, per WhatsApp oder per E-Mail zu kontaktieren. *',
    'I would also like property news and offers from Black Swan Real Estate.': 'Ich möchte außerdem Immobiliennachrichten und Angebote von Black Swan Real Estate erhalten.',
    'Submit enquiry': 'Anfrage senden',
    'Enquiry contact and optional marketing are separate choices. Do not include identity documents or sensitive financial information.': 'Die Kontaktaufnahme zu Ihrer Anfrage und optionale Werbung sind getrennte Entscheidungen. Bitte übermitteln Sie keine Ausweisdokumente oder sensiblen Finanzdaten.',
}
PLACEHOLDERS = {
    'Your name': 'Ihr vollständiger Name',
    'Include country code': 'Mit Ländervorwahl',
    'Your current country': 'Ihr derzeitiges Wohnsitzland',
    'If you prefer email': 'Wenn Sie E-Mail bevorzugen',
    'Community or area': 'Stadtteil oder Wohngebiet',
    'Your indicative budget': 'Ihr ungefähres Gesamtbudget',
    'Share preferred bedrooms, handover timing or other requirements.': 'Gewünschte Anzahl der Schlafzimmer, Übergabetermin oder weitere Wünsche.',
}


class GermanHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        raw = self.get_starttag_text()
        for original, translated in PLACEHOLDERS.items():
            raw = raw.replace('placeholder="' + original + '"', 'placeholder="' + escape(translated, quote=True) + '"')
        if dict(attrs).get('class') in ('bsl-form-preview', 'bsl-note'):
            raw = raw.replace('lang="en"', 'lang="de"')
        self.parts.append(raw)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag): self.parts.append('</' + tag + '>')
    def handle_comment(self, data): self.parts.append('<!--' + data + '-->')
    def handle_entityref(self, name): self.parts.append('&' + name + ';')
    def handle_charref(self, name): self.parts.append('&#' + name + ';')

    def handle_data(self, data):
        core = data.strip()
        if core == 'before submitting.':
            self.parts.append('.')
            return
        self.parts.append(data.replace(core, TEXT[core], 1) if core in TEXT else data)


def translate_body(body):
    parser = GermanHTML()
    parser.feed(body)
    parser.close()
    return ''.join(parser.parts)
