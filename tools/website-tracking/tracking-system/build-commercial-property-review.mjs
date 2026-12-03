import {createHash} from 'node:crypto';

const TYPES = ['Office', 'Retail', 'Showroom', 'Warehouse', 'Industrial'];
const TYPE_LIST = TYPES.map(type => `'${type}'`).join(', ');
const BASE_TYPES = "['Apartment','Townhouse','Villa','Other / to discuss']";
export const COMMERCIAL_REVIEW_INPUTS = Object.freeze({
  protocol: '347fb027ff4f5288fcd0844e67ad7f6b6aa971ba3460952d90bbec2d23737e54',
  parent: '451962e0062d659e89b06912181306fb64e8030b547f7439b01aa4d0626c83e6',
  receiver: '99a75af2b4ae9c16c756335df8f7dba38774ad491a3d8fcb9ede9ec5beddeb42',
});

function derive(bytes, name, replacements) {
  if (createHash('sha256').update(bytes).digest('hex') !== COMMERCIAL_REVIEW_INPUTS[name]) {
    throw new Error(`COMMERCIAL_REVIEW_PREIMAGE_CHANGED ${name}`);
  }
  let source = Buffer.from(bytes).toString('utf8');
  const eol = source.includes('\r\n') ? '\r\n' : '\n';
  for (const [before, after] of replacements) {
    const anchor = before.replaceAll('\n', eol);
    if (source.split(anchor).length !== 2) throw new Error(`COMMERCIAL_REVIEW_ANCHOR_CHANGED ${name}`);
    source = source.replace(anchor, () => after.replaceAll('\n', eol));
  }
  return source;
}

export function buildCommercialProtocol(bytes) {
  return derive(bytes, 'protocol', [
    ["const SERVICES = [", `const COMMERCIAL_PROPERTY_TYPES = [${TYPE_LIST}];\nconst SERVICES = [`],
    [`    if (!allowed($p->property_type, ${BASE_TYPES}, true)) return false;`,
     `    $property_types = ${BASE_TYPES};
    if (in_array($p->role, ['resale', 'tenant'], true)) {
        $property_types = array_merge($property_types, COMMERCIAL_PROPERTY_TYPES);
    }
    if (!allowed($p->property_type, $property_types, true)) return false;`],
  ]);
}

export function buildCommercialParent(bytes) {
  return derive(bytes, 'parent', [
    ['    return is_string($body) && strlen($body) <= 40000 ? $body : null;',
     `    if (!is_string($body) || strlen($body) > 40000) return null;
    if (!defined('BSRE_COMMERCIAL_OPTIONS_ENABLED') || BSRE_COMMERCIAL_OPTIONS_ENABLED !== true ||
        !in_array($name, ['resale', 'rent'], true)) return $body;

    $anchor = '<option value="Other / to discuss">Other / to discuss</option>';
    if (substr_count($body, $anchor) !== 1) return $body;
    $choices = '';
    foreach (COMMERCIAL_PROPERTY_TYPES as $type) {
        $choices .= '<option value="' . esc_attr($type) . '">' . esc_html($type) . '</option>';
    }
    return str_replace($anchor, $choices . $anchor, $body);`],
  ]);
}

export function buildCommercialReceiver(bytes) {
  return derive(bytes, 'receiver', [
    ["var LEAD_TAB = ", `var COMMERCIAL_PROPERTY_TYPES = [${TYPE_LIST}];\nvar LEAD_TAB = `],
    ["mail:p.MAIL_ENABLED === 'true' };", "mail:p.MAIL_ENABLED === 'true', commercial:p.COMMERCIAL_INTAKE_ENABLED === 'true' };"],
    [`  oneOf_(n.property_type,${BASE_TYPES},true);`,
     `  var propertyTypes = ${BASE_TYPES};
  if (n.role === 'resale' || n.role === 'tenant') propertyTypes = propertyTypes.concat(COMMERCIAL_PROPERTY_TYPES);
  oneOf_(n.property_type,propertyTypes,true);`],
    ["    var now = new Date().toISOString(), lead = 'BSRE-'+Utilities.getUuid(), event = 'evt_'+Utilities.getUuid();",
     `    // Stop fresh commercial rows when disabled. Keep exact retries for durable receipts above.
    if (COMMERCIAL_PROPERTY_TYPES.indexOf(p.property_type) >= 0 && !cfg.commercial) throw new Error('VALIDATION_FAILED');
    var now = new Date().toISOString(), lead = 'BSRE-'+Utilities.getUuid(), event = 'evt_'+Utilities.getUuid();`],
  ]);
}
