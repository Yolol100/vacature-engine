/**
 * Vacature Radar: controlled 30-minute registered-source discovery for a bound Apps Script.
 *
 * No Cloudflare, paid API, applicant submission or canonical Register writes.
 * All discoveries are UNVERIFIED leads in the EXISTING Radar spreadsheet.
 * A user must intentionally run enableVacatureRadar() in the Apps Script editor.
 */
var VACATURE_RADAR = {
  registerId: '1Owg3s5ZzPuCYTucp6ArgUNoWijKDr2TwvgbAUsJWdz0',
  radarId: '1uLr7snvnCw2JmzdIL_yN4Jln0tMZJnOZK-mfh_DygwQ',
  specsUrl: 'https://raw.githubusercontent.com/Yolol100/vacature-engine/main/ingestion/source-specs.deploy.json',
  allowedSchedule: 'apps_script_30m_safe_feed_and_on_demand_deep',
  legacySchedule: 'apps_script_15m_fastlane_and_on_demand_deep',
  maxRequests: 35,
  maxJobsPerSource: 250,
  maxNewRows: 150,
  maxRuntimeMs: 105000,
  publicBatchSize: 12,
  publicMaxHtmlChars: 180000,
  publicMaxCandidates: 100,
  verifyMaxRowsPerRun: 15,
  verifyMaxFetchesPerRun: 4,
  verifyMinRemainingMs: 25000,
  verifyRecheckMs: 48 * 60 * 60 * 1000
};

var RADAR_LEAD_COLUMNS = [
  'candidate_key', 'first_seen_utc', 'last_seen_utc', 'source_id',
  'source_job_id', 'employer', 'title', 'official_or_board_url',
  'published_hint', 'location', 'review_status', 'source_type',
  'review_note'
];

function radarTab_(file, title) {
  var tab = file.getSheetByName(title);
  if (!tab) throw new Error('Required sheet is missing: ' + title);
  return tab;
}

function radarRecordMap_(sheet) {
  var values = sheet.getDataRange().getValues();
  if (!values.length) throw new Error('Missing headers in: ' + sheet.getName());
  var header = values[0].map(function (x) { return String(x || '').trim(); });
  var names = {};
  header.forEach(function (name, i) {
    if (name) {
      if (Object.prototype.hasOwnProperty.call(names, name)) {
        throw new Error('Duplicate column: ' + name);
      }
      names[name] = i;
    }
  });
  return { header: header, names: names, values: values.slice(1) };
}

function radarSafeCell_(value) {
  var text = String(value == null ? '' : value).slice(0, 1200);
  return /^[=+\-@\t\r]/.test(text) ? "'" + text : text;
}

function radarNormalizeUrl_(value) {
  if (typeof value !== 'string' || !/^https:\/\/[a-z0-9][a-z0-9.-]*\//i.test(value)) return '';
  var noFragment = value.split('#', 1)[0];
  var pieces = noFragment.split('?');
  var host = pieces[0].match(/^https:\/\/([^/:]+)/i);
  if (!host || /(?:^|\.)(?:localhost|local|internal)$/.test(host[1].toLowerCase())) return '';
  if (/^\d+\.\d+\.\d+\.\d+$/.test(host[1])) return '';
  if (pieces.length === 1) return pieces[0].replace(/\/+$/, '');
  var filtered = pieces.slice(1).join('?').split('&').filter(function (parameter) {
    var key = parameter.split('=')[0].toLowerCase();
    return !!key && !/^utm_|^(?:fbclid|gclid|msclkid)$/.test(key);
  });
  return pieces[0].replace(/\/+$/, '') + (filtered.length ? '?' + filtered.join('&') : '');
}

function radarRelevant_(title, description, family) {
  var t = String(title || '').toLowerCase();
  var d = String(description || '').slice(0, 16000).toLowerCase()
    .replace(/<[^>]+>/g, ' ').replace(/&nbsp;|&#160;/g, ' ');
  // A standalone engineering, operations, sales, AI or product role is not
  // WordPress work merely because the company uses a WordPress website.
  if (/\b(?:manager|management|director|head of|vp|vice president|chief executive|chief technology|team lead|technical lead)\b/.test(t)) return false;
  if (/\b(ai automation|sales engineer|systems engineer|onboarding engineer|product designer|mobile developer|data engineer)\b/.test(t) &&
      !/\b(wordpress|woocommerce|elementor|gutenberg|acf|wpml)\b/.test(t)) return false;
  // WordPress in an employer/product name does not turn sales, marketing or AI into web work.
  if (/\b(?:marketer|marketing (?:specialist|strategist|coordinator)|sales support|sales specialist|applied ai developer|business intelligence|data scientist)\b/.test(t)) return false;
  if (/\b(wordpress|woocommerce|elementor|gutenberg|wpml|acf)\b/.test(t)) return true;
  var relevantTitle = /\b(web\s?designer|web\s?developer|frontend|front.end|php developer|php engineer|website|web ux|web ui|theme developer|plugin developer)\b/.test(t);
  var relevantDuty = /(?:build|develop|maintain|customiz|migrat|implement|design|support|create|work with|bouwen|ontwikkel|onderhoud|beheer|ontwerp|migrer|plugins|themes)[\s\S]{0,90}\b(wordpress|woocommerce|elementor|gutenberg|acf|wpml)\b|\b(wordpress|woocommerce|elementor|gutenberg|acf|wpml)\b[\s\S]{0,90}(?:build|develop|maintain|customiz|migrat|implement|design|support|create|bouwen|ontwikkel|onderhoud|beheer|ontwerp|plugins|themes)/.test(d);
  if (relevantTitle && relevantDuty) return true;
  return family.indexOf('web_design_development') !== -1 &&
    /\bweb\s?designer\b|\bfront.?end\b|\bwebsite\b|\bweb developer\b|\bweb ux\b/.test(t);
}

function radarPublicationMs_(hint) {
  var text = String(hint == null ? '' : hint).trim();
  if (!text) return NaN;
  // Himalayas pubDate is Unix seconds. Also accept milliseconds only
  // when the exact integer shape is present; don't guess other numbers.
  if (/^\d{10}$/.test(text)) return Number(text) * 1000;
  if (/^\d{13}$/.test(text)) return Number(text);
  return Date.parse(text);
}

function radarReview_(job, config, nowMs) {
  var maxAge = Number(config.max_posting_age_days);
  if (!Number.isFinite(maxAge) || maxAge < 1 || maxAge > 90) maxAge = 7;
  var published = radarPublicationMs_(job.publishedHint);
  if (Number.isFinite(published) && published > nowMs + 86400000) {
    return {status: 'date_conflict_review', alert: false, reason: 'Future publication hint'};
  }
  if (Number.isFinite(published) && nowMs - published > maxAge * 86400000) {
    return {status: 'historical_review', alert: false, reason: 'Posting hint older than ' + maxAge + ' days'};
  }
  if (!Number.isFinite(published)) {
    return {status: 'date_unknown_review', alert: false, reason: 'Original posting date unverified'};
  }
  var geo = (String(job.location || '') + ' ' + String(job.description || '').slice(0, 10000)).toLowerCase()
    .replace(/<[^>]+>/g, ' ');
  var location = String(job.location || '').toLowerCase();
  if (/\b(?:us|usa|united states|canada)\s*(?:only|based|residents)|(?:only|based|residents)\s*(?:in|from)\s*(?:us|usa|united states|canada)\b/.test(geo) &&
      !/\b(?:netherlands|europe|emea|worldwide|global)\b/.test(location)) {
    return {status: 'geography_restricted_review', alert: false, reason: 'North America restriction; check NL eligibility'};
  }
  // Worldwide discovery must not be confused with permission to work from NL.
  // Known employer restrictions are quarantined before any email alert.
  if (/\b(?:w[- ]?2 only|us payroll only|us employees only|us work authorization required|must (?:reside|live|work|be based) in (?:the )?(?:us|u\.?s\.?a?\.?|united states)|no international hiring)\b/.test(geo)) {
    return {status: 'geography_restricted_review', alert: false, reason: 'Employer payroll, residency or work-authorization restriction'};
  }
  if (/\b(hybrid|on.site|in.office|office.based)\b/.test(location)) {
    return {status: 'not_fully_remote_review', alert: false, reason: 'Location indicates hybrid/on-site'};
  }
  var remote = /\b(remote|fully remote|work from anywhere|distributed|thuiswerken|op afstand)\b/.test(geo);
  // Employer location and candidate geography take priority. A job
  // description may mention Europe as a *customer market* while the
  // role is restricted to Spain or another country.
  var eligibleGeo = /\b(netherlands|nederland|europe|eu remote|emea|worldwide|global|anywhere)\b/.test(location);
  if (!eligibleGeo && /^\s*remote\s*$/.test(location)) {
    var directEligibility = /\b(?:work|working)\s+from\s+anywhere\s+(?:in|within|across)\s+(?:the\s+)?(?:netherlands|nederland|europe|emea)\b|\b(?:you\s+can\s+be\s+)?based\s+anywhere\s+(?:in|within|across)\s+(?:the\s+)?(?:netherlands|nederland|europe|emea)\b|\b(?:work|working)\s+(?:from\s+)?(?:the\s+)?(?:netherlands|nederland|europe|emea)\b/.test(geo);
    eligibleGeo = directEligibility ||
      /\b(?:candidates?|applicants?|residents?|working from|hire|hiring)\b[\s\S]{0,60}\b(?:netherlands|nederland|europe|emea|worldwide|anywhere)\b/.test(geo);
  }
  if (!remote || !eligibleGeo) {
    return {status: 'remote_nl_unknown_review', alert: false, reason: 'Full remote and NL eligibility still unverified'};
  }
  // This is only a promising observation, never proof of employer eligibility.
  return {status: 'needs_official_review', alert: true, reason: 'Recent remote/NL signal; official verification still required'};
}

function radarKnownUrls_(register, radar) {
  var found = {};
  var targets = [
    {sheet: radarTab_(register, 'Vacatures'), columns: ['canonical_url', 'official_url']},
    {sheet: radarTab_(register, 'Applications'), columns: ['application_url']},
    {sheet: radarTab_(register, 'JobSnapshots'), columns: ['canonical_url']},
    {sheet: radarTab_(radar, 'Nieuwe vacatures'), columns: ['officiele_url']}
  ];
  targets.forEach(function (target) {
    var mapped = radarRecordMap_(target.sheet);
    target.columns.forEach(function (column) {
      var index = mapped.names[column];
      if (index == null) return;
      mapped.values.forEach(function (row) {
        var url = radarNormalizeUrl_(String(row[index] || ''));
        if (url && !radarSharedCareersUrl_(url)) found[url] = true;
      });
    });
  });
  return found;
}

function radarIdentity_(employer, title) {
  var clean = function (x) { return String(x || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim().replace(/\s+/g, ' '); };
  var e = clean(employer), t = clean(title);
  return e && t ? e + '::' + t : '';
}

function radarSharedCareersUrl_(url) {
  var normalized = radarNormalizeUrl_(url);
  if (!normalized) return false;
  var match = normalized.match(/^https:\/\/([^/]+)(\/[^?]*)?(\?.*)?$/i);
  if (!match) return false;
  var host = match[1].toLowerCase();
  var pathname = String(match[2] || '/').replace(/\/+$/, '').toLowerCase() || '/';
  // Employer careers overviews, including ordinary pagination, are not role URLs.
  var listing = /^(?:\/(?:careers?|jobs?|vacatures?|werken-bij|werkenbij|work-with-us|open-positions|openings|join-us|join-our-team|opportunities|about\/careers?|company\/careers?|career\/openings|job-openings))(?:\/page\/\d+)?$/.test(pathname);
  if (listing) return true;
  // Hosted ATS tenant landing pages; an actual provider job path remains distinct.
  if (/^(?:jobs\.lever\.co|boards\.greenhouse\.io|job-boards\.greenhouse\.io|apply\.workable\.com|jobs\.ashbyhq\.com|careers\.personio\.(?:de|com))$/.test(host)) {
    return /^\/[a-z0-9_-]+(?:\/page\/\d+)?$/i.test(pathname);
  }
  if (/^(?:careers?|jobs?|werkenbij|vacatures?)\./.test(host)) {
    return pathname === '/' || /^\/page\/\d+$/.test(pathname);
  }
  return false;
}

// A shared listing URL is never a sufficient job identity. A stable ATS job ID
// distinguishes equal-title openings; when absent, title and employer do.
function radarObservationKey_(spec, row) {
  var provider = String(spec.adapter || '');
  var source = String(row.sourceId || spec.source_id || '');
  var jobId = String(row.jobId || '').trim();
  var shared = radarSharedCareersUrl_(row.url);
  var role = radarIdentity_(row.employer, row.title);
  if (!shared && jobId) return provider + ':' + source + ':' + jobId;
  if (!role) return '';
  // The role disambiguator makes two different roles on one general URL distinct.
  // Keep a real ATS-specific ID so two equal-title job postings stay distinct.
  var explicitId = jobId && jobId !== row.url &&
    !radarSharedCareersUrl_(jobId) ? jobId : '';
  return provider + ':' + source + ':' + (explicitId || radarNormalizeUrl_(row.url)) +
    ':role:' + encodeURIComponent(role).slice(0, 350);
}

function radarSources_(register) {
  var mapped = radarRecordMap_(radarTab_(register, 'Bronnen'));
  var ids = {};
  mapped.values.forEach(function (row) {
    if (String(row[mapped.names.status] || '').toLowerCase() === 'active') {
      ids[String(row[mapped.names.source_id] || '')] = true;
    }
  });
  if (!Object.keys(ids).length) throw new Error('No approved active source IDs');
  return ids;
}

function radarConfig_(register) {
  var mapped = radarRecordMap_(radarTab_(register, 'Config'));
  var config = {}, position = {};
  mapped.values.forEach(function (row, i) {
    var key = String(row[mapped.names.key] || '');
    if (key) {
      config[key] = String(row[mapped.names.value] == null ? '' : row[mapped.names.value]);
      position[key] = i + 2;
    }
  });
  return { config: config, rows: position };
}

function radarHttp_(url, allowRedirects) {
  var response = UrlFetchApp.fetch(url, {
    muteHttpExceptions: true,
    followRedirects: allowRedirects === true,
    headers: {Accept: 'application/json, application/rss+xml, application/xml, text/xml'}
  });
  var status = response.getResponseCode();
  if (status !== 200) {
    var failure = new Error('Source HTTP ' + status);
    if (status === 429 || status === 503) {
      failure.retryAt = radarRetryAfterMs_(response.getAllHeaders(), Date.now());
    }
    throw failure;
  }
  // Large official Greenhouse boards (GitLab ~3.9 MB) cannot use the
  // previous 2.5 MB ceiling. Keep a bounded 4.25 MB overall budget.
  var raw = response.getContentText();
  if (raw.length > 4250000) throw new Error('Source response exceeds safety budget');
  return raw;
}

function radarRetryAfterMs_(headers, nowMs) {
  var key = Object.keys(headers || {}).filter(function (name) {
    return name.toLowerCase() === 'retry-after';
  })[0];
  var value = key && headers[key];
  if (Array.isArray(value)) value = value[0];
  var text = String(value || '').trim();
  if (!text) return 0;
  if (/^\d+$/.test(text)) {
    var delayed = nowMs + Number(text) * 1000;
    return Number.isSafeInteger(delayed) ? delayed : 0;
  }
  var date = Date.parse(text);
  return Number.isFinite(date) && date > nowMs ? date : 0;
}

function radarFetchSource_(spec) {
  var url = radarSpecUrl_(spec);
  if (!url) throw new Error('Unsupported approved source');
  try {
    // Public ATS sources use directly verified HTTPS endpoints; no redirects.
    return radarHttp_(url);
  } catch (error) {
    if (spec.adapter !== 'greenhouse' ||
        !/Source response exceeds safety budget/.test(String(error))) throw error;
    // Official Greenhouse jobs list without full descriptions is smaller.
    // Do not silently label missing descriptions as verified role matches.
    return radarHttp_(url.replace('content=true', 'content=false'));
  }
}

function radarSpecUrl_(spec) {
  var account = String(spec.account || '');
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,80}$/.test(account)) return '';
  switch (spec.adapter) {
    case 'greenhouse':
      return 'https://boards-api.greenhouse.io/v1/boards/' + encodeURIComponent(account) + '/jobs?content=true';
    case 'ashby':
      return 'https://api.ashbyhq.com/posting-api/job-board/' + encodeURIComponent(account) + '?includeCompensation=true';
    case 'lever':
      var region = spec.options && spec.options.api_region === 'eu' ? 'api.eu.lever.co' : 'api.lever.co';
      return 'https://' + region + '/v0/postings/' + encodeURIComponent(account) + '?mode=json&limit=100';
    case 'workable':
      // Direct official widget endpoint; avoid the old 302 hop that caused live cooldowns.
      return 'https://apply.workable.com/api/v1/widget/accounts/' + encodeURIComponent(account) + '?details=true';
    case 'personio':
      return 'https://' + account + '.jobs.personio.com/xml?language=en';
    case 'teamtailor':
      return spec.source_id === 'teamtailor' && account === 'servebolt' &&
        spec.employer === 'Servebolt' &&
        spec.endpoint === 'https://careers.servebolt.com/jobs.rss' &&
        spec.options && spec.options.registry_source_id === 'company-servebolt' ?
        spec.endpoint : '';
    case 'wordpressjobs':
      return ['development', 'design', 'general', 'support', 'plugin-development'].indexOf(account) !== -1 ?
        'https://jobs.wordpress.net/job_category/' + account + '/feed/' : '';
    case 'weworkremotely':
      return account === 'programming' ?
        'https://weworkremotely.com/categories/remote-programming-jobs.rss' : '';
    case 'remoteok':
      return account === 'global' ? 'https://remoteok.com/api' : '';
    case 'himalayas':
      return account === 'global' ?
        'https://himalayas.app/jobs/api/search?q=wordpress&sort=recent&page=1' : '';
    case 'jobicy':
      return account === 'global' ?
        'https://jobicy.com/api/v2/remote-jobs?count=100&tag=wordpress' : '';
    case 'remotive':
      return account === 'global' ?
        'https://remotive.com/api/remote-jobs' : '';
    case 'smartrecruiters':
      return 'https://api.smartrecruiters.com/v1/companies/' +
        encodeURIComponent(account) + '/postings?limit=100&offset=0&destination=PUBLIC';
    default:
      return '';
  }
}

function radarXmlChildText_(item, name) {
  var child = item.getChild(name);
  return child ? child.getText() : '';
}

function radarCandidates_(spec, raw) {
  var jobs = [];
  var adapter = spec.adapter;
  if (['greenhouse', 'ashby', 'lever', 'workable', 'smartrecruiters',
       'remoteok', 'himalayas', 'jobicy', 'remotive'].indexOf(adapter) !== -1) {
    var parsed = JSON.parse(raw);
    if (adapter === 'lever' || adapter === 'remoteok') {
      if (!Array.isArray(parsed)) throw new Error('Feed response is not an array');
      jobs = parsed;
    } else if (adapter === 'smartrecruiters') {
      jobs = parsed && (parsed.content || parsed.postings);
      if (!Array.isArray(jobs)) throw new Error('SmartRecruiters response has no postings');
    } else {
      if (!parsed || !Array.isArray(parsed.jobs)) throw new Error('ATS/feed response has no jobs');
      jobs = parsed.jobs;
    }
  } else {
    if (adapter === 'teamtailor' && /<!DOCTYPE|<!ENTITY/i.test(raw)) {
      throw new Error('Unexpected Teamtailor RSS declaration');
    }
    var document = XmlService.parse(raw);
    var root = document.getRootElement();
    if (adapter === 'personio') {
      jobs = root.getChildren('position').map(function (item) {
        return {
          id: radarXmlChildText_(item, 'id'),
          title: radarXmlChildText_(item, 'name'),
          url: 'https://' + spec.account + '.jobs.personio.com/job/' +
            encodeURIComponent(radarXmlChildText_(item, 'id')),
          office: radarXmlChildText_(item, 'office'),
          published: radarXmlChildText_(item, 'createdAt')
        };
      });
    } else {
      var channel = root.getChild('channel');
      if (!channel) throw new Error('RSS channel missing');
      jobs = channel.getChildren('item').map(function (item) {
        return {
          id: radarXmlChildText_(item, 'guid'),
          title: radarXmlChildText_(item, 'title'),
          url: radarXmlChildText_(item, 'link'),
          published: radarXmlChildText_(item, 'pubDate'),
          remoteStatus: radarXmlChildText_(item, 'remoteStatus'),
          description: radarXmlChildText_(item, 'description')
        };
      });
    }
  }
  return jobs.slice(0, VACATURE_RADAR.maxJobsPerSource).map(function (job) {
    var title, url, jobId, dateHint, location, description, note;
    if (!job || typeof job !== 'object' || (adapter === 'ashby' && job.isListed === false)) return null;
    if (adapter === 'greenhouse') {
      title = job.title; url = job.absolute_url; jobId = job.id;
      dateHint = job.first_published || ''; location = job.location && job.location.name;
      description = job.content; note = 'ATS discovery; first_published when available';
    } else if (adapter === 'ashby') {
      title = job.title; url = job.jobUrl; jobId = job.id;
      dateHint = job.publishedAt || ''; location = job.location;
      description = job.descriptionPlain || job.descriptionHtml;
      if (job.workplaceType && String(job.workplaceType).toLowerCase() !== 'remote') return null;
      note = 'Ashby publishedAt can mean republished; original date unverified';
    } else if (adapter === 'lever') {
      title = job.text; url = job.hostedUrl; jobId = job.id;
      dateHint = ''; location = job.categories && job.categories.location;
      description = job.descriptionPlain || job.description;
      if (job.workplaceType && String(job.workplaceType).toLowerCase() !== 'remote') return null;
      note = 'Lever createdAt is not original employer posting proof';
    } else if (adapter === 'workable') {
      title = job.title; url = job.url || job.shortlink; jobId = job.id || job.shortcode;
      dateHint = job.published_on || ''; location = job.location && job.location.location_str;
      if (!location && Array.isArray(job.locations)) {
        location = job.locations.map(function (entry) {
          return entry && (entry.location_str || entry.country) || '';
        }).filter(Boolean).join(', ');
      }
      if (!location) location = [job.city, job.country].filter(Boolean).join(', ');
      if (job.telecommuting === true && location) location = 'Remote - ' + location;
      if (job.telecommuting === true && !location) location = 'Remote';
      description = job.description || job.full_description;
      note = 'Workable public listing; original date and NL eligibility still unverified';
    } else if (adapter === 'teamtailor') {
      title = job.title; url = job.url;
      var identity = String(url || '').match(/^https:\/\/careers\.servebolt\.com\/jobs\/([1-9]\d*)-[a-z0-9-]+\/?(?:[?#].*)?$/i);
      if (!identity) return null;
      var remoteStatus = String(job.remoteStatus || '').trim().toLowerCase();
      if (/^(hybrid|none|on[ -]?site|temporary)$/.test(remoteStatus)) return null;
      location = /^(fully|fully remote|remote)$/.test(remoteStatus) ? 'Remote' : '';
      jobId = identity[1]; dateHint = job.published || '';
      description = job.description;
      note = 'Employer Teamtailor feed; original date and NL eligibility still unverified';
    } else if (adapter === 'smartrecruiters') {
      title = job.name || job.title; jobId = job.id || job.uuid;
      // The public list may omit a job-specific application link. Never
      // fabricate one from a provider ID: wait for official detail review.
      url = job.applyUrl || '';
      dateHint = job.releasedDate || job.publicationDate || '';
      location = job.location && (job.location.city || job.location.country);
      description = '';
      note = 'SmartRecruiters listing only; review exact official job link';
    } else if (adapter === 'remoteok') {
      title = job.position; url = job.apply_url || job.url; jobId = job.id;
      dateHint = job.date || ''; location = job.location || 'Remote';
      description = job.description || ''; 
      note = 'Remote OK aggregator: official employer role and date unverified';
    } else if (adapter === 'himalayas') {
      title = job.title; url = job.applicationLink; jobId = job.guid;
      dateHint = job.pubDate || '';
      location = Array.isArray(job.locationRestrictions) ?
        job.locationRestrictions.map(function (v) { return typeof v === 'string' ? v : (v && v.name || ''); }).join(', ') :
        '';
      description = job.description || ''; 
      note = 'Himalayas discovery only: provider date may differ from first publish';
    } else if (adapter === 'jobicy') {
      title = job.jobTitle; url = job.url; jobId = job.id;
      dateHint = job.pubDate || ''; location = job.jobGeo || 'Remote';
      description = job.jobDescription || '';
      note = 'Jobicy discovery only: employer confirmation required';
    } else if (adapter === 'remotive') {
      title = job.title; url = job.url; jobId = job.id;
      dateHint = job.publication_date || ''; location = job.candidate_required_location || 'Remote';
      description = job.description || '';
      note = 'Remotive delayed discovery feed, employer date unverified';
    } else {
      title = job.title; url = job.url; jobId = job.id;
      dateHint = job.published || ''; location = job.office || '';
      description = job.description || '';
      note = 'RSS/XML discovery date is not independently verified employer original';
    }
    var canonical = radarNormalizeUrl_(String(url || ''));
    if (!title || !canonical) return null;
    return {
      sourceId: spec.source_id,
      sourceType: spec.source_type,
      jobId: String(spec.account || '') + ':' + String(jobId || canonical),
      // An RSS category such as 'general' is not the hiring employer.
      employer: String(spec.employer || (adapter === 'wordpressjobs' ? '' : spec.account) || ''),
      title: String(title),
      url: canonical,
      publishedHint: String(dateHint || ''),
      location: String(location || ''),
      description: String(description || ''),
      note: note
    };
  }).filter(Boolean);
}

/**
 * Run by the authenticated user's installable 30-minute clock trigger.
 * Return new UNVERIFIED leads, not verified matches or applications.
 */

// All live active registered IDs remain authoritative, including discovery portals
// that are not direct job feeds. GET reachability is NOT vacancy verification.
function radarPublicSources_(register) {
  var rows = radarRecordMap_(radarTab_(register, 'Bronnen'));
  return rows.values.filter(function (r) {
    return String(r[rows.names.status] || '').trim().toLowerCase() === 'active';
  }).map(function (r) {
    return {
      id: String(r[rows.names.source_id] || ''),
      name: String(r[rows.names.source_name] || ''),
      type: String(r[rows.names.source_type] || ''),
      url: String(r[rows.names.base_url] || '')
    };
  });
}

function radarPublicRequestUrl_(source, searchIndex) {
  var url = String(source.url || '');
  if (source.id === 'google-jobs') {
    // Google is an optional public discovery route, not an ATS or paid API.
    var queries = [
      'remote WordPress WooCommerce developer jobs',
      'remote Elementor web designer Europe jobs',
      'fully remote frontend web developer WordPress',
      'remote website designer developer Netherlands worldwide'
    ];
    return 'https://www.google.com/search?q=' +
      encodeURIComponent(queries[searchIndex % queries.length]) + '&tbs=qdr:w';
  }
  if (!/^https:\/\/[a-z0-9][a-z0-9.-]*\//i.test(url) ||
      /[\s\r\n\\<>"'@]/.test(url)) return '';
  var host = url.match(/^https:\/\/([^/:?#]+)/i);
  if (!host || /(?:^|\.)(?:localhost|local|internal)$/i.test(host[1]) ||
      /^\d+\.\d+\.\d+\.\d+$/.test(host[1])) return '';
  return url;
}

function radarPublicRoleUrl_(value, baseUrl) {
  var v = String(value || '').replace(/&amp;/gi, '&').trim();
  if (/^\/url\?q=/i.test(v)) {
    v = decodeURIComponent((v.split(/[?&]q=/)[1] || '').split('&')[0]);
  }
  if (v[0] === '/' && v[1] !== '/') {
    var host = String(baseUrl).match(/^(https:\/\/[^/]+)/i);
    if (!host) return '';
    v = host[1] + v;
  }
  if (/^https:\/\/[a-z0-9][a-z0-9.-]*$/i.test(v)) v += '/';
  return radarNormalizeUrl_(v);
}

function radarPublicJobPostings_(raw, source, url) {
  var html = String(raw || '').slice(0, VACATURE_RADAR.publicMaxHtmlChars);
  var result = [], seen = {}, scripts = /<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi, match;
  function visit(item, depth) {
    if (!item || depth > 5 || result.length >= 8) return;
    if (Array.isArray(item)) {
      item.slice(0, 60).forEach(function (x) { visit(x, depth + 1); });
      return;
    }
    if (typeof item !== 'object') return;
    var ty = item['@type'], jobPosting = ty === 'JobPosting' ||
      Array.isArray(ty) && ty.indexOf('JobPosting') !== -1;
    if (jobPosting) {
      var link = radarPublicRoleUrl_(item.url || '', url);
      var title = String(item.title || '').trim().slice(0, 180);
      var details = String(item.description || '').slice(0, 4000);
      var remote = /TELECOMMUTE/i.test(String(item.jobLocationType || '')) ||
        /\b(fully remote|100% remote|work from anywhere)\b/i.test(details);
      var region = item.applicantLocationRequirements;
      if (Array.isArray(region)) region = region[0];
      var location = region && (region.name || region.address && region.address.addressCountry) || '';
      if (remote) location = 'Remote' + (location ? ' - ' + String(location) : '');
      var organisation = item.hiringOrganization || {};
      var employer = String(organisation.name || source.name || '').slice(0, 150);
      if (link && title && remote && !seen[link]) {
        seen[link] = true;
        result.push({
          sourceId: source.id, sourceType: source.type, jobId: link,
          employer: employer, title: title, url: link,
          publishedHint: String(item.datePosted || ''),
          location: location, description: details,
          note: 'Public JobPosting schema only; employer/ATS and NL eligibility unverified'
        });
      }
    }
    if (item['@graph']) visit(item['@graph'], depth + 1);
  }
  while ((match = scripts.exec(html)) && result.length < 8) {
    if (!/type\s*=\s*['"]application\/ld\+json['"]/i.test(match[1])) continue;
    try { visit(JSON.parse(match[2].trim()), 0); } catch (e) { /* invalid data are not jobs */ }
  }
  return result;
}

function radarPublicRemoteLinks_(raw, source, url) {
  // Link text itself must say both a relevant role and remote: do not
  // infer a remote job from a general careers page or a Google query.
  var html = String(raw || '').slice(0, VACATURE_RADAR.publicMaxHtmlChars);
  var matches = /<a\b[^>]*href\s*=\s*["']([^"'<>]{3,1200})["'][^>]*>([\s\S]{0,400}?)<\/a\s*>/gi;
  var result = [], seen = {}, m;
  while ((m = matches.exec(html)) && result.length < 5) {
    var title = m[2].replace(/<[^>]+>/g, ' ').replace(/&(?:nbsp|amp);/gi, ' ')
      .replace(/\s+/g, ' ').trim().slice(0, 180);
    if (!/\bremote\b/i.test(title) ||
        !/\b(?:wordpress|woocommerce|elementor|gutenberg|web\s?design|web\s?develop|front.?end|website)\b/i.test(title)) continue;
    var link = radarPublicRoleUrl_(m[1], url);
    if (!link || seen[link] || /^https:\/\/(?:www\.)?google\./i.test(link)) continue;
    // Listing overview URLs are not evidence of a distinct opening.
    if (radarSharedCareersUrl_(link)) continue;
    seen[link] = true;
    result.push({
      sourceId: source.id, sourceType: source.type, jobId: link,
      employer: source.name, title: title, url: link,
      publishedHint: '', location: 'Remote', description: '',
      note: 'Remote link-text discovery only; official role/date/NL eligibility unverified'
    });
  }
  return result;
}

function radarPublicHealthSheet_(radar, runRows) {
  var name = 'Broncontrole 30m';
  var tab = radar.getSheetByName(name) || radar.insertSheet(name);
  var header = ['source_id','source_type','source_url','attempted_utc',
    'http_result','remote_candidate_links','coverage_note'];
  var previousLast = tab.getLastRow();
  if (previousLast && header.some(function (x, i) {
    return String(tab.getRange(1, i + 1).getValue() || '') !== x;
  })) throw new Error('30-minute source log header conflict');
  if (tab.getMaxRows() < runRows.length + 1) {
    tab.insertRowsAfter(tab.getMaxRows(), runRows.length + 1 - tab.getMaxRows());
  }
  if (!previousLast) {
    tab.getRange(1, 1, 1, header.length).setValues([header]);
    tab.setFrozenRows(1);
  }
  if (runRows.length) {
    tab.getRange(2, 1, runRows.length, header.length).setValues(runRows);
  }
  // This tab is a last-run snapshot, not a source registry. Old rows beyond
  // the current active inventory must not claim they were checked this run.
  // Clear only A:G; never touch historic Register rows or adjacent notes.
  if (previousLast > runRows.length + 1) {
    tab.getRange(runRows.length + 2, 1,
      previousLast - runRows.length - 1, header.length).clearContent();
  }
}

// Conservative HTTP-only discovery: no browser JS execution, no paid search,
// no CAPTCHA bypass. Every source is given an honest per-round outcome.
function radarSweepPublicRegistry_(register, radar, props, started, known, oldKeys, family, config) {
  var sources = radarPublicSources_(register);
  var rows = {}, additions = [], attempts = 0, errors = 0, googleStatus = 'not_attempted';
  var searchIndex = Math.max(0, Number(props.getProperty('VACATURE_RADAR_GOOGLE_CURSOR') || 0) || 0);
  var cursor = Math.max(0, Number(props.getProperty('VACATURE_RADAR_PUBLIC_CURSOR') || 0) || 0);
  if (sources.length) cursor %= sources.length;
  var rotated = sources.slice(cursor).concat(sources.slice(0, cursor));
  var now = new Date().toISOString();
  var size = VACATURE_RADAR.publicBatchSize;
  for (var start = 0; start < rotated.length; start += size) {
    if (Date.now() - started >= VACATURE_RADAR.maxRuntimeMs) break;
    var batch = rotated.slice(start, start + size), req = [], queued = [];
    batch.forEach(function (source) {
      var link = radarPublicRequestUrl_(source, searchIndex);
      var cooldown = Number(props.getProperty('RADAR_PUBLIC_RETRY_' + source.id) || 0);
      if (!link) {
        rows[source.id] = [source.id,source.type,source.url,'','invalid_url',0,
          'No safe public HTTPS endpoint'];
      } else if (cooldown > started) {
        rows[source.id] = [source.id,source.type,source.url,'','cooldown',0,
          'Do not retry before ' + new Date(cooldown).toISOString()];
      } else {
        queued.push({source:source,link:link});
        req.push({url:link,method:'get',followRedirects:false,
          muteHttpExceptions:true,headers:{Accept:'text/html, application/ld+json'}});
      }
    });
    if (!queued.length) continue;
    attempts += queued.length;
    var responses;
    try { responses = UrlFetchApp.fetchAll(req); } catch (error) {
      errors += queued.length;
      queued.forEach(function (entry) {
        rows[entry.source.id] = [entry.source.id,entry.source.type,entry.source.url,now,
          'request_batch_failed',0,'Network or script provider restricted batch'];
      });
      continue;
    }
    queued.forEach(function (entry, i) {
      var source = entry.source, status = 0, count = 0, note = '';
      try {
        var response = responses[i], http = response.getResponseCode();
        status = http;
        if (http === 200) {
          var body = response.getContentText().slice(0,VACATURE_RADAR.publicMaxHtmlChars);
          var candidateRows = radarPublicJobPostings_(body, source, entry.link)
            .concat(radarPublicRemoteLinks_(body, source, entry.link));
          candidateRows.forEach(function (job) {
            if (additions.length >= VACATURE_RADAR.publicMaxCandidates ||
                !radarRelevant_(job.title,job.description,family)) return;
            var review = radarReview_(job,config,started);
            if (review.status === 'not_fully_remote_review' ||
                review.status === 'geography_restricted_review') return;
            var key = radarObservationKey_({adapter:source.id === 'google-jobs' ?
              'google_public' : 'public_html', source_id:source.id},job);
            var normalized = radarNormalizeUrl_(job.url);
            if (!key || oldKeys[key] || (!radarSharedCareersUrl_(job.url) && known[normalized])) return;
            oldKeys[key] = true;
            if (!radarSharedCareersUrl_(job.url)) known[normalized] = true;
            additions.push([
              key,now,now,job.sourceId,job.jobId,job.employer,job.title,
              job.url,job.publishedHint,job.location,review.status,
              job.sourceType,job.note + '; ' + review.reason
            ].map(radarSafeCell_));
            count++;
          });
          note = 'Reachable public HTML; no JS rendering; no complete site vacancy audit';
        } else {
          errors++;
          note = 'Access limited or HTTP error; no vacancy count asserted';
          if (http === 429 || http === 403 || http === 401) {
            var retryAt = http === 429 ?
              radarRetryAfterMs_(response.getAllHeaders(),started) : 0;
            props.setProperty('RADAR_PUBLIC_RETRY_' + source.id,
              String(Math.max(started + (http === 429 ? 3600000 : 12 * 3600000),retryAt)));
          }
        }
      } catch (error) {
        errors++; note = 'HTML parsing or fetch response unavailable';
      }
      var outcome = 'http_' + (status || 'error');
      if (source.id === 'google-jobs') googleStatus = outcome +
        (count ? '_with_candidates' : '_no_qualified_links');
      rows[source.id] = [source.id,source.type,source.url,now,outcome,count,note];
    });
  }
  var checkedIds = Object.keys(rows), attemptCount = checkedIds.filter(function (id) {
    return !!rows[id][3];
  }).length;
  var pending = sources.filter(function (source) { return !rows[source.id]; });
  pending.forEach(function (source) {
    rows[source.id] = [source.id,source.type,source.url,'','time_budget_not_reached',0,
      'Coverage incomplete; retry on next 30-minute run'];
  });
  var output = sources.map(function (source) { return rows[source.id]; });
  radarPublicHealthSheet_(radar,output);
  if (sources.some(function (source) {return source.id === 'google-jobs';})) {
    props.setProperty('VACATURE_RADAR_GOOGLE_CURSOR',String(searchIndex + 1));
  }
  props.setProperty('VACATURE_RADAR_PUBLIC_CURSOR',
    String(sources.length ? (cursor + start) % sources.length : 0));
  return {total:sources.length,attempted:attemptCount,errors:errors,
    pending:pending.length,added:additions,googleStatus:googleStatus};
}

function radarEnsure30MinuteTrigger_(properties) {
  var marker = 'VACATURE_RADAR_TRIGGER_30M_V1';
  var triggers = ScriptApp.getProjectTriggers().filter(function (trigger) {
    return trigger.getHandlerFunction() === 'runVacatureRadar';
  });
  if (triggers.length > 1) throw new Error('Multiple Radar triggers: no automatic migration');
  if (properties.getProperty(marker) === 'done' && triggers.length === 1)
    return '30m_already_configured';
  if (triggers.length === 0) throw new Error('No existing Radar trigger; install manually');
  var replacement = ScriptApp.newTrigger('runVacatureRadar').timeBased()
    .everyMinutes(30).create();
  try {
    ScriptApp.deleteTrigger(triggers[0]);
    properties.setProperty(marker,'done');
  } catch (error) {
    try { ScriptApp.deleteTrigger(replacement); } catch (cleanupError) {}
    throw error;
  }
  return '30m_trigger_migrated';
}


// Manual editor executions have no event.triggerUid. Inspect ONLY the
// migration marker and trigger count; never recreate/delete a trigger here.
function radarManualTriggerState_(properties) {
  var installed = ScriptApp.getProjectTriggers().filter(function (trigger) {
    return trigger.getHandlerFunction() === 'runVacatureRadar';
  });
  if (installed.length > 1) return 'multiple_triggers_no_change';
  if (installed.length < 1) return 'no_trigger';
  return properties.getProperty('VACATURE_RADAR_TRIGGER_30M_V1') === 'done' ?
    '30m_already_configured' : 'manual_interval_unverified';
}


// Scheduled public-browser worker writes only publicly observable job postings
// to its isolated data branch. Validate against live active Bronnen before any
// unverified Radar intake. Never read or publish application history in Actions.
function radarWorkerParse_(raw, activeSources, nowMs) {
  var data = JSON.parse(raw);
  var sources = activeSources || [];
  if (!data || data.schema_version !== 1 ||
      !Array.isArray(data.sources) || !Array.isArray(data.observations) ||
      !Array.isArray(data.google) || data.source_count !== sources.length ||
      data.sources.length !== sources.length || data.observations.length > 150) {
    throw new Error('Public worker schema or live source-count mismatch');
  }
  var time = Date.parse(String(data.generated_at || ''));
  if (!isFinite(time) || time < nowMs - 3 * 60 * 60 * 1000 ||
      time > nowMs + 10 * 60 * 1000) throw new Error('Public worker data stale or future-dated');
  var index = {};
  sources.forEach(function (s) {
    if (!s.id || index[s.id]) throw new Error('Duplicate active Register source');
    index[s.id] = s;
  });
  var seen = {};
  data.sources.forEach(function (s) {
    var id = String(s.source_id || '');
    var canonical = index[id];
    if (!canonical || seen[id] || canonical.url !== s.url ||
        typeof s.status !== 'string') {
      throw new Error('Untrusted or stale public source inventory');
    }
    seen[id] = true;
  });
  var attempted = 0, errors = 0, browserCount = 0, delegated = 0;
  var logs = sources.map(function (s) {
    var item = data.sources.filter(function (entry) {
      return entry.source_id === s.id;
    })[0];
    var checked = String(item.checked_at || '');
    var code = String(item.status || '').slice(0, 55);
    var browser = String(item.browser || '').slice(0, 40);
    if (code === 'delegated_fastlane') {
      if (checked || browser !== 'not_attempted') {
        throw new Error('Delegated source cannot claim independent browser coverage');
      }
      delegated++;
    } else {
      if (checked) attempted++;
      if (code !== 'http_200') errors++;
    }
    if (browser === 'rendered') browserCount++;
    return [s.id,s.type,s.url,checked,code,Number(item.candidate_count || 0),
      String(item.coverage || '').slice(0, 100) +
      '; browser=' + browser];
  });
  var google = data.google.map(function (q) {
    return String(q.status || 'not_available') + '/' +
      String(q.browser || 'not_attempted');
  });
  return {
    observations: data.observations, logs: logs, registered: sources.length,
    attempted: attempted, errors: errors, delegated: delegated,
    pending: sources.length - attempted - delegated,
    browserCount: browserCount,
    googleStatus: google.length ? google.join(', ').slice(0, 200) : 'not_checked',
    generatedAt: String(data.generated_at)
  };
}

function radarWorkerRows_(observations, sourceList, known, oldKeys, family, config, nowMs) {
  var sourceMap = {}, added = [], already = {};
  sourceList.forEach(function (s) {sourceMap[s.id] = s;});
  (observations || []).slice(0, 150).forEach(function (item) {
    if (!item || item.review_status !== 'unverified') return;
    var s = sourceMap[String(item.source_id || '')];
    if (!s) return;
    var title = String(item.title || '').slice(0, 180);
    var desc = String(item.description || '').slice(0, 800);
    var location = String(item.location || '').slice(0, 180);
    // Reject overview/category links and non-website marketing/sales roles.
    // A role word like WordPress or 'front end' by itself is not evidence.
    if (/\b(?:browse|more|search|find)\b.{0,45}\bjobs?\b|(?:remote[ -]?)?(?:wordpress|front[ -]?end|frontend|web[ -]?developer)\b.{0,35}\bjobs\b/i.test(title) ||
        /\b(marketer|marketing|sales support|sales specialist|lending manager)\b/i.test(title) ||
        /\b(remote[ -]?friendly|u\.?s\.?[ -]+based|usa[ -]+based|us only|usa only|uk only|w2 only)\b/i.test(title + ' ' + location + ' ' + desc)) return;
    // Core gates precede optional publication-date checks.
    if (!radarRelevant_(title, desc, family) ||
        !/\b(remote|telecommut)\b/i.test(location) ||
        /\b(hybrid|on[ -]?site|in.office|us only|usa only|united states only|uk only|w2 only)\b/i.test(location + ' ' + desc)) return;
    var url = radarNormalizeUrl_(String(item.url || ''));
    var sharedListing = radarSharedCareersUrl_(url);
    if (!url || (!sharedListing && already[url])) return;
    // Search snippets are NOT proof of an individual opening. Keep general
    // service directories, Reddit project discussions and listing pages out.
    if (/^\s*hire\b|\bfor hire\b|\b\d{2,}\+?\s+remote\b.{0,45}\broles?\b/i.test(title) ||
        /https:\/\/[^/]*(?:reddit\.com)\//i.test(url) ||
        /\/(?:hire-developers|hire-remote|hire-wordpress)\//i.test(url) ||
        /^https:\/\/(?:www\.)?jobgether\.com\/remote-jobs\/[^/]+\/?(?:\?.*)?$/i.test(url)) return;
    var employer = String(item.employer || s.name || '').slice(0, 120);
    var role = {
      sourceId: s.id, sourceType: s.type, jobId: String(item.job_id || url).slice(0, 500),
      employer: employer, title: title, url: url, location: location,
      publishedHint: String(item.published_hint || '').slice(0, 40),
      description: desc, note: String(item.evidence || 'public browser discovery').slice(0, 180)
    };
    var key = radarObservationKey_({adapter:'public_browser',source_id:s.id},role);
    if (!key || oldKeys[key] ||
        (!sharedListing && known[url])) return;
    var result = radarReview_(role,config,nowMs);
    if (result.status === 'not_fully_remote_review' ||
        result.status === 'geography_restricted_review') return;
    oldKeys[key] = true;
    if (!sharedListing) {
      already[url] = true;
      known[url] = true;
    }
    var stamp = new Date(nowMs).toISOString();
    added.push([
      key,stamp,stamp,role.sourceId,role.jobId,role.employer,role.title,
      role.url,role.publishedHint,role.location,result.status,role.sourceType,
      'Public GitHub browser-worker: ' + role.note + '; ' + result.reason
    ].map(radarSafeCell_));
  });
  return added;
}

function radarWorkerImport_(register,radar,activeIds,known,oldKeys,family,config,started) {
  var sourceList = radarPublicSources_(register);
  if (sourceList.length !== Object.keys(activeIds).length)
    throw new Error('Register source identities disagree');
  var feed = radarHttp_(
    'https://raw.githubusercontent.com/Yolol100/vacature-engine/radar-public-data/latest.json');
  var parsed = radarWorkerParse_(feed,sourceList,started);
  var added = radarWorkerRows_(parsed.observations,sourceList,known,oldKeys,
                               family,config,started);
  radarPublicHealthSheet_(radar,parsed.logs);
  return {
    total:parsed.registered,attempted:parsed.attempted,
    delegated:parsed.delegated,errors:parsed.errors,pending:parsed.pending,
    candidates:added.length,added:added,
    googleStatus:parsed.googleStatus,
    browserStatus:parsed.browserCount + ' public JS-pagina(s) gerenderd; onvolledige vacaturedekking',
    generatedAt:parsed.generatedAt
  };
}

// Safe, rotating evidence-only verification. No applicant data is exported,
// no final verification is granted and no applications are submitted.
function radarVerificationHost_(url) {
  var normalized = radarNormalizeUrl_(String(url || ''));
  var match = normalized.match(/^https:\/\/([a-z0-9.-]+)(?:\/|$)/i);
  return match ? match[1].toLowerCase() : '';
}

function radarVerificationAllowed_(url, sourceId, activeSources) {
  var host = radarVerificationHost_(url);
  if (!host || radarSharedCareersUrl_(url)) return false;
  // A recognizable ATS host alone is NOT sufficient: discovery/aggregator
  // IDs must never claim an official ATS verification by borrowing its URL.
  var officialRoots = {
    'greenhouse': ['boards.greenhouse.io','ats'],
    'lever': ['jobs.lever.co','ats'],
    'ashby': ['jobs.ashbyhq.com','ats'],
    'workable': ['apply.workable.com','ats'],
    'personio': ['www.personio.com','ats'],
    'wordpress-jobs': ['jobs.wordpress.net','job_board']
  };
  var official=officialRoots[String(sourceId)] || null;
  if (official) {
    var expected=official[0],type=official[1];
    var approved=(activeSources || []).some(function (s) {
      return s.id === sourceId && s.type === type &&
        radarVerificationHost_(s.url) === expected;
    });
    if (approved) {
      if (sourceId === 'greenhouse' &&
          /^(?:job-boards|boards)\.greenhouse\.io$/.test(host)) return true;
      if (sourceId === 'personio' &&
          /^(?:careers\.personio\.(?:de|com))$/.test(host)) return true;
      if (host === expected) return true;
    }
  }
  // Public ATS tenant hosts need BOTH an exact, active Register ATS source
  // and an approved provider-root mapping. Never trust arbitrary subdomains
  // or promote an indexed vacancy without original date/NL eligibility.
  var tenantRoots = {
    'freshteam-ats':'freshteam.com',
    'workday':'www.myworkdayjobs.com',
    'softgarden-ats':'career.softgarden.de',
    'successfactors-ats':'career2.successfactors.eu'
  };
  var root = Object.prototype.hasOwnProperty.call(tenantRoots,String(sourceId)) ?
    tenantRoots[String(sourceId)] : '';
  if (root && (activeSources || []).some(function (source) {
    return source.id === sourceId && source.type === 'ats' &&
      radarVerificationHost_(source.url) === root;
  })) {
    if (sourceId === 'freshteam-ats' && /^[a-z0-9-]+\.freshteam\.com$/.test(host)) return true;
    if (sourceId === 'workday' && /^(?:[a-z0-9-]+\.)+myworkdayjobs\.com$/.test(host)) return true;
    if (sourceId === 'softgarden-ats' && /^(?:[a-z0-9-]+\.)+career\.softgarden\.de$/.test(host)) return true;
    if (sourceId === 'successfactors-ats' && /^career[0-9]+\.successfactors\.eu$/.test(host)) return true;
  }
  // Employer-owned hosts must match the exact active Register source.
  return (activeSources || []).some(function (source) {
    return source.id === sourceId && source.type === 'employer_direct' &&
      radarVerificationHost_(source.url) === host;
  });
}

function radarVerificationEvidence_(row, html, nowMs, config) {
  var url = radarNormalizeUrl_(String(row[7] || ''));
  var source = {id:String(row[3] || ''),type:String(row[11] || ''),
    name:String(row[5] || '')};
  // Page metadata are provisional employer statements, not independent proof
  // that a vacancy is open, originally posted recently or legally NL-eligible.
  var posts = radarPublicJobPostings_(html, source, url);
  var match = posts.filter(function (post) {
    return radarNormalizeUrl_(post.url) === url;
  })[0];
  if (!match) return {status:'AUTO_OFFICIAL_PAGE_REVIEW',
    reason:'Exacte vacature met remote JobPosting-gegevens ontbreekt of is niet leesbaar'};
  if (radarIdentity_('role',match.title) !==
      radarIdentity_('role',String(row[6] || ''))) {
    return {status:'AUTO_ROLE_CONFLICT_REVIEW',
      reason:'Functietitel wijkt af van de geregistreerde vacature'};
  }
  var posted = radarPublicationMs_(match.publishedHint);
  var ageDays = Number(config.max_posting_age_days || 7);
  if (!isFinite(ageDays) || ageDays < 1 || ageDays > 90) ageDays = 7;
  if (!isFinite(posted)) return {status:'AUTO_DATE_UNKNOWN_REVIEW',
    reason:'Geen oorspronkelijke publicatiedatum op exacte vacaturepagina'};
  if (posted > nowMs + 86400000) return {status:'AUTO_DATE_CONFLICT_REVIEW',
    reason:'Vacaturepagina bevat een publicatiedatum in de toekomst'};
  if (nowMs - posted > ageDays * 86400000) return {status:'AUTO_OLDER_DATE_REVIEW',
    reason:'Vacaturepagina toont een datum buiten de toegestane ' + ageDays + ' dagen'};
  // Europe, EMEA or worldwide is not by itself proof that NL hires are allowed.
  if (!/^Remote\s*-\s*(?:the\s+)?(?:Netherlands|Nederland)(?:\b|\s*[,;])/i.test(match.location)) {
    return {status:'AUTO_NL_PERMISSION_REVIEW',
      reason:'Volledig remote gesignaleerd, maar Nederland niet expliciet als werkland genoemd'};
  }
  var actualDuties = String(match.description || '').toLowerCase()
    .replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');
  var dutyTerm = /\b(?:wordpress|woocommerce|elementor|gutenberg|acf|websites?|front.?end|web design|web development)\b/.test(actualDuties);
  var dutyAction = /\b(?:build|develop|design|maintain|support|customiz|implement|migrat|create|bouwen|ontwikkel|ontwerp|onderhoud|beheer)\b/.test(actualDuties);
  if (!radarRelevant_(match.title,match.description,
      String(config.target_role_families || '').split(',')) || !dutyTerm || !dutyAction) {
    return {status:'AUTO_DUTIES_REVIEW',
      reason:'Materiele web/WordPress-taken onvoldoende aangetoond op vacaturepagina'};
  }
  return {status:'AUTO_EVIDENCE_READY_REVIEW',
    reason:'Exacte vacaturepagina noemt remote Nederland, relevante taken en recente datePosted; oorspronkelijke datum, openstelling, authenticiteit en kandidaatfit blijven onafhankelijk te bevestigen'};
}

function radarVerificationFetch_(url,maxFetches) {
  // One tightly bounded same-host HTTPS canonical redirect is acceptable.
  // NEVER follow cross-host, private, non-HTTPS, looped or listing redirects.
  var urlNow = radarNormalizeUrl_(String(url || ''));
  var startHost = radarVerificationHost_(urlNow);
  var allowed = Math.max(1,Math.min(2,Number(maxFetches || 1)));
  if (!urlNow || !startHost || radarSharedCareersUrl_(urlNow)) {
    return {fetches:0,status:'AUTO_INVALID_URL_REVIEW',
      reason:'Geen exact goedgekeurde HTTPS vacaturelink'};
  }
  for (var n=0;n<allowed;n++) {
    var response = UrlFetchApp.fetch(urlNow, {
      muteHttpExceptions:true,followRedirects:false,
      headers:{Accept:'text/html, application/xhtml+xml'}
    });
    var status = response.getResponseCode();
    if ([301,302,307,308].indexOf(status) !== -1) {
      var heads = response.getAllHeaders ? response.getAllHeaders() : {};
      var nextRaw = String(heads.Location || heads.location || '').trim();
      if (/^\/[^\/]/.test(nextRaw)) nextRaw = 'https://' + startHost + nextRaw;
      var next = radarNormalizeUrl_(nextRaw);
      if (!next || radarVerificationHost_(next) !== startHost ||
          radarSharedCareersUrl_(next) || next === urlNow) {
        return {fetches:n+1,status:'AUTO_REDIRECT_REVIEW',
          reason:'HTTP-doorverwijzing buiten dezelfde exacte HTTPS vacature of terug naar zichzelf'};
      }
      if (n+1 >= allowed) {
        return {fetches:n+1,status:'AUTO_REDIRECT_REVIEW',
          reason:'Veilige doorverwijzing herkend maar verzoekbudget is opgebruikt'};
      }
      urlNow = next;
      continue;
    }
    if (status !== 200) {
      return {fetches:n+1,status:status === 401 || status === 403 || status === 429 || status >= 500 ?
        'AUTO_SOURCE_BLOCKED_REVIEW' : 'AUTO_HTTP_REVIEW',
        reason:'Officiele pagina gaf HTTP ' + status + '; niet als gesloten of geverifieerd behandelen'};
    }
    var headers = response.getAllHeaders ? response.getAllHeaders() : {};
    var mime = String(headers['Content-Type'] || headers['content-type'] || '').toLowerCase();
    if (mime && !/text\/html|application\/xhtml\+xml/.test(mime)) {
      return {fetches:n+1,status:'AUTO_CONTENT_TYPE_REVIEW',reason:'Onverwacht response-type op vacaturepagina'};
    }
    var html = response.getContentText();
    if (html.length > 180000) {
      return {fetches:n+1,status:'AUTO_PAGE_TOO_LARGE_REVIEW',reason:'HTML groter dan veiligheidsbudget'};
    }
    return {html:html,finalUrl:urlNow,fetches:n+1};
  }
  return {fetches:allowed,status:'AUTO_REDIRECT_REVIEW',reason:'Geen definitieve HTTPS vacaturepagina bereikt'};
}

function radarVerifyExistingCandidates_(register, radar, config, started, props) {
  var summary = {status:'idle',considered:0,requests:0,updated:0,
    evidenceReady:0,blocked:0,manualPreserved:0};
  var sheet = radarTab_(radar,'Bronvondsten');
  var mapped = radarRecordMap_(sheet);
  var columns = ['Hercontrole (UTC)','Uitkomst hercontrole',
    'Bewijs en resterende onzekerheid','Gecontroleerde URL'];
  if (columns.some(function (x,i) { return mapped.header[13+i] !== x; })) {
    summary.status = 'review_columns_mismatch';
    return summary;
  }
  var rows = mapped.values;
  if (!rows.length) return summary;
  var sources = radarPublicSources_(register), active = {};
  sources.forEach(function (source) {active[source.id] = source;});
  var cursor = Math.max(0,Number(props.getProperty('VACATURE_RADAR_VERIFY_CURSOR') || 0) || 0) % rows.length;
  var scanned = 0;
  var nowMs = Date.now();
  // Cheap in-memory skips must not consume the per-run review limit.
  // Inspect at most one full rotation and cap actual N:Q writes and HTTPS fetches.
  while (scanned < rows.length &&
         summary.considered < Math.min(rows.length,VACATURE_RADAR.verifyMaxRowsPerRun) &&
         summary.requests < VACATURE_RADAR.verifyMaxFetchesPerRun &&
         Date.now() - started < VACATURE_RADAR.maxRuntimeMs - VACATURE_RADAR.verifyMinRemainingMs) {
    var index = (cursor + scanned) % rows.length, row = rows[index];
    scanned++;
    if (!row[0] || !active[String(row[3] || '')] ||
        /^(?:excluded_|closed_official$|historical_review$|geography_restricted_review$|not_fully_remote_review$)/.test(String(row[10] || ''))) continue;
    var previous = String(row[14] || '');
    var hasHumanEvidence = row.slice(13,17).some(function (value) {
      return String(value == null ? '' : value).trim() !== '';
    });
    var isOwnAutomaticEvidence = previous.indexOf('AUTO_') === 0 &&
      String(row[15] || '').indexOf('Automatische voorlopige broncontrole:') === 0;
    if (hasHumanEvidence && !isOwnAutomaticEvidence) {
      summary.manualPreserved++;
      continue;
    }
    var at = Date.parse(String(row[13] || ''));
    if (previous && isFinite(at) && nowMs - at < VACATURE_RADAR.verifyRecheckMs) continue;
    var url = radarNormalizeUrl_(String(row[7] || ''));
    var outcome;
    if (!url) outcome = {status:'AUTO_INVALID_URL_REVIEW',reason:'Geen veilige HTTPS vacature-URL'};
    else if (!radarVerificationAllowed_(url,String(row[3] || ''),sources)) {
      outcome = {status:'AUTO_AGGREGATOR_OR_LISTING_REVIEW',
        reason:'Geen exacte officiële werkgever/ATS-vacaturepagina bewezen; zoek officiële vacaturelink'};
    } else {
      summary.requests++;
      try {
        var fetch = radarVerificationFetch_(url,
          VACATURE_RADAR.verifyMaxFetchesPerRun - summary.requests + 1);
        // Reserve one request before UrlFetchApp; count a second same-host
        // redirect fetch against the same global four-request safety budget.
        summary.requests += Math.max(0,Math.min(1,Number(fetch.fetches || 1)-1));
        outcome = fetch.html == null ? fetch : radarVerificationEvidence_(row,fetch.html,nowMs,config);
      } catch (error) {
        outcome = {status:'AUTO_SOURCE_BLOCKED_REVIEW',
          reason:'HTTPS-bron kon niet veilig worden opgehaald; geen oordeel over vacaturestatus'};
      }
    }
    // Each write updates only N:Q. Never overwrite the manual status or notes
    // in K/M, or manually approved O values.
    sheet.getRange(index + 2,14,1,4).setValues([[
      new Date(nowMs).toISOString(),outcome.status,
      'Automatische voorlopige broncontrole: ' + outcome.reason, url
    ].map(radarSafeCell_)]);
    summary.considered++;
    summary.updated++;
    if (outcome.status === 'AUTO_EVIDENCE_READY_REVIEW') summary.evidenceReady++;
    if (outcome.status === 'AUTO_SOURCE_BLOCKED_REVIEW') summary.blocked++;
  }
  props.setProperty('VACATURE_RADAR_VERIFY_CURSOR',String((cursor + scanned) % rows.length));
  summary.status = summary.updated ? 'checked_pending_manual_evidence' :
    scanned ? 'no_candidates_due' : 'runtime_budget_exhausted';
  return summary;
}


/**
 * Derived, fully repeatable triage for EVERY Radar candidate. This is not a
 * second vacancy register and cannot promote a lead to verified or submitted.
 * The canonical human status and notes in Bronvondsten are never modified.
 * Exact official-page checks remain bounded by radarVerifyExistingCandidates_.
 */
function radarCandidateAssessmentRows_(rows, activeSources, checkedAt) {
  var active = {};
  (activeSources || []).forEach(function (source) { active[source.id] = true; });
  return (rows || []).filter(function (row) { return !!row[0]; }).map(function (row) {
    var sourceId = String(row[3] || '');
    var status = String(row[10] || '');
    var signal = String(row[14] || '');
    var url = radarNormalizeUrl_(String(row[7] || ''));
    var decision = 'OFFICIELE_VERIFICATIE_NODIG';
    var next = 'Controleer originele datum, volledig remote Nederland, functietaken en werkgever/ATS.';
    if (!active[sourceId]) {
      decision = 'BRON_NIET_ACTIEF';
      next = 'Historische kandidaat; geen nieuwe bronopvraag zonder heractivering in Register.';
    } else if (/^excluded_/.test(status) || status === 'project_lead_review') {
      decision = 'BUITEN_VACATURE_SELECTIE';
      next = 'Geen bewezen passende individuele vacature; bestaande uitsluiting behouden.';
    } else if (status === 'closed_official') {
      decision = 'ALS_GESLOTEN_GEMARKEERD';
      next = 'Bestaande bronbeoordeling behouden; niet opnieuw openen zonder werkgeversbewijs.';
    } else if (status === 'historical_review') {
      decision = 'HISTORISCHE_BRONHINT';
      next = 'Bronhint ouder dan beleidsvenster; oorspronkelijke datum niet zelfstandig bewezen.';
    } else if (status === 'geography_restricted_review') {
      decision = 'NL_NIET_TOEGESTAAN_VOLGENS_BRON';
      next = 'Bronvermelding wijst op landbeperking; onafhankelijke NL-bevestiging ontbreekt.';
    } else if (status === 'existing_register_role_review') {
      decision = 'BESTAANDE_REGISTER_MATCH_CONTROLEREN';
      next = 'Vergelijk exact rol-ID en sollicitatiehistorie; niets opnieuw indienen.';
    } else if (signal === 'Buiten NL') {
      decision = 'NL_NIET_TOEGESTAAN_VOLGENS_BRON';
      next = 'Bestaande handmatige hercontrole geeft een landbeperking aan; behoud het bewijs.';
    } else if (signal === 'Onvoldoende functiematch') {
      decision = 'FUNCTIEMATCH_NIET_BEWEZEN';
      next = 'Bestaande handmatige hercontrole meldt onvoldoende relevante websitetaken.';
    } else if (signal === 'Buiten 7 dagen op bronhint') {
      decision = 'HISTORISCHE_BRONHINT';
      next = 'Bestaande bronhint is ouder dan zeven dagen; originele datum blijft onbewezen.';
    } else if (signal === 'AUTO_EVIDENCE_READY_REVIEW') {
      decision = 'VOORBEWIJS_NOG_HANDMATIG_CONTROLEREN';
      next = 'Officiele pagina heeft voorlopig datum/NL/taken-signaal; onafhankelijk bevestigen.';
    } else if (/^AUTO_(?:OLDER_DATE|DATE_CONFLICT)_REVIEW$/.test(signal)) {
      decision = 'DATUM_OP_OFFICIELE_PAGINA_ONZEKER';
      next = 'Oorspronkelijke publicatiedatum en openstelling opnieuw controleren.';
    } else if (status === 'role_scope_unverified_review') {
      decision = 'FUNCTIEMATCH_NIET_BEWEZEN';
      next = 'Materiele WordPress-, WooCommerce-, Elementor- of websitetaken ontbreken.';
    } else if (!url || !radarVerificationAllowed_(url,sourceId,activeSources)) {
      decision = 'OFFICIELE_VACATURELINK_NIET_BEWEZEN';
      next = 'Vind exacte werkgever/ATS-vacature; aggregators en zoekpagina zijn geen bewijs.';
    } else if (status === 'date_unknown_review') {
      decision = 'OFFICIELE_DATUMCONTROLE_NODIG';
      next = 'Officiele URL beschikbaar; oorspronkelijke datum en openstelling zijn onbewezen.';
    } else if (status === 'remote_nl_unknown_review') {
      decision = 'REMOTE_NL_CONTROLE_NODIG';
      next = 'Officiele URL beschikbaar; expliciete toestemming om vanuit NL te werken ontbreekt.';
    }
    return [
      row[0],sourceId,String(row[6] || ''),String(row[7] || ''),
      status,decision,next,signal || 'geen_paginacontrole',
      String(row[13] || ''),checkedAt
    ].map(radarSafeCell_);
  });
}

// A stable read-only projection; only derived audit tabs are modified here.
// Never clear/rewrite the canonical Bronvondsten, Register or application tabs.
function radarWriteAuditSnapshot_(radar, name, header, rows) {
  var tab = radar.getSheetByName(name) || radar.insertSheet(name);
  var previousLast = tab.getLastRow();
  if (previousLast && header.some(function (column, i) {
    return String(tab.getRange(1,i+1).getValue() || '') !== column;
  })) throw new Error('Audit tab header conflict: ' + name);
  if (rows.length > 5000) throw new Error('Audit row budget exceeded');
  if (tab.getMaxRows() < rows.length + 1) {
    tab.insertRowsAfter(tab.getMaxRows(), rows.length + 1 - tab.getMaxRows());
  }
  if (!previousLast) {
    tab.getRange(1,1,1,header.length).setValues([header]);
    tab.setFrozenRows(1);
  }
  if (rows.length) {
    tab.getRange(2,1,rows.length,header.length).setValues(rows);
  }
  if (previousLast > rows.length + 1) {
    tab.getRange(rows.length+2,1,previousLast-rows.length-1,header.length).clearContent();
  }
}

/**
 * Read the only authoritative private candidate profile evidence from the
 * Register. Never publish these claims/IDs to the GitHub browser worker.
 * Inactive evidence and unsupported confidence levels are not used.
 */
function radarActiveProfileEvidence_(register) {
  var mapped = radarRecordMap_(radarTab_(register,'CandidateEvidence'));
  ['evidence_id','claim','confidence','active'].forEach(function (key) {
    if (mapped.names[key] == null) throw new Error('Profile evidence schema conflict: ' + key);
  });
  return mapped.values.filter(function (row) {
    return String(row[mapped.names.active] || '').toLowerCase() === 'true' &&
      /^(?:high|medium)$/i.test(String(row[mapped.names.confidence] || '')) &&
      !!String(row[mapped.names.claim] || '').trim();
  }).map(function (row) {
    return {id:String(row[mapped.names.evidence_id] || ''),
      claim:String(row[mapped.names.claim] || '')};
  }).filter(function (item) {return !!item.id;});
}

// Every automatic gate is a *preliminary* evidence signal. None of these
// statuses authorizes an application, a final verified claim or a new Register
// vacancy. Empty evidence is UNKNOWN, never proof of an empty job market.
function radarFourGateRows_(rows,sources,evidence,family,nowMs) {
  var active={};
  (sources || []).forEach(function (source) {active[source.id]=source;});
  var terms=[
    /wordpress|woocommerce|elementor|gutenberg|\bacf\b|\bphp\b/i,
    /front[ -]?end|html|css|javascript|react|vue/i,
    /web design|web designer|website|web develop|\bux\b|\bui\b|figma|accessibility|wcag/i
  ];
  return (rows || []).filter(function (row) {return !!row[0];}).map(function (row) {
    var sid=String(row[3] || ''), status=String(row[10] || ''),
      human=String(row[14] || ''), url=radarNormalizeUrl_(String(row[7] || '')),
      title=String(row[6] || ''), src=active[sid];
    var direct=!!(src && /^(?:ats|employer_direct|job_board)$/.test(src.type) &&
      radarVerificationAllowed_(url,sid,sources));
    var official=direct ? 'PAGINA_NOG_CONTROLEREN' : 'OFFICIELE_LINK_ONBEWEZEN';
    if (/^AUTO_(?:SOURCE_BLOCKED|HTTP|PAGE_TOO_LARGE|REDIRECT)_REVIEW$/.test(human)) {
      official='PAGINA_NIET_BEWEZEN_OF_GEBLOKKEERD';
    } else if (direct && human === 'AUTO_EVIDENCE_READY_REVIEW') {
      official='OFFICIELE_PAGINA_VOORBEWIJS';
    }
    var date='ORIGINELE_DATUM_ONBEKEND';
    if (status === 'historical_review' || human === 'Buiten 7 dagen op bronhint') {
      date='OUD_OF_HISTORISCH_SIGNAAL';
    } else if (human === 'AUTO_OLDER_DATE_REVIEW') {
      date='BUITEN_ZEVEN_DAGEN_OP_PAGINA';
    } else if (direct && human === 'AUTO_EVIDENCE_READY_REVIEW') {
      date='DATEPOSTED_VOORBEWIJS_NIET_ORIGINEEL';
    }
    var nl='REMOTE_NL_NIET_BEWEZEN';
    if (status === 'geography_restricted_review' || human === 'Buiten NL') {
      nl='NL_GEBLOKKEERD';
    } else if (direct && human === 'AUTO_EVIDENCE_READY_REVIEW') {
      nl='NL_WERKLOCATIE_VOORBEWIJS';
    }
    var profile='FUNCTIE_EISEN_NOG_NIET_BEWEZEN',matched=[];
    if (/^excluded_/.test(status) || status === 'role_scope_unverified_review' ||
        status === 'project_lead_review' || human === 'Onvoldoende functiematch' ||
        human === 'AUTO_DUTIES_REVIEW' || human === 'AUTO_ROLE_CONFLICT_REVIEW') {
      profile='FUNCTIE_NIET_PASSEND';
    } else if (src && radarRelevant_(title,'',String(family || '').split(','))) {
      var bucket=terms.findIndex(function (re) {return re.test(title);});
      if (bucket !== -1) matched=(evidence || []).filter(function (item) {
        return terms[bucket].test(String(item.claim || ''));
      }).map(function (item) {return item.id;}).slice(0,4);
      if (matched.length) profile='PROFIEL_VOORBEWIJS_TAKEN_NOG_CHECKEN';
    }
    var decision=(nl === 'NL_GEBLOKKEERD' || profile === 'FUNCTIE_NIET_PASSEND' ||
        status === 'closed_official' || status === 'historical_review' ||
        /^excluded_/.test(status) || !src) ? 'UITGESLOTEN_OF_HISTORISCH' :
      'TWIJFELGEVAL_NOG_GEEN_VOLLEDIG_BEWIJS';
    var reason=decision === 'UITGESLOTEN_OF_HISTORISCH' ?
      'Bestaande harde blokkade/historische melding; geen automatische goedkeuring' :
      'Vereist onafhankelijke werkgever/ATS, originele datum, NL-toestemming en rolvereisten';
    return [row[0],sid,title,String(row[7] || ''),
      official,date,nl,profile,decision,
      matched.join(', '),reason,new Date(nowMs).toISOString()].map(radarSafeCell_);
  });
}

function radarFourGateAudit_(register,radar,config,nowMs) {
  var candidates=radarRecordMap_(radarTab_(radar,'Bronvondsten'));
  var sources=radarPublicSources_(register);
  if (RADAR_LEAD_COLUMNS.some(function (key,i) {return candidates.header[i] !== key;})) {
    throw new Error('Four-gate audit candidate schema conflict');
  }
  var evidence=radarActiveProfileEvidence_(register);
  if (!evidence.length) throw new Error('No active verified profile evidence');
  var rows=radarFourGateRows_(candidates.values,sources,evidence,
    String(config.target_role_families || ''),nowMs);
  var header=['candidate_key','source_id','title','candidate_url',
    'official_link_gate','original_date_gate','remote_nl_gate','profile_fit_gate',
    'decision_not_final','private_evidence_ids','missing_proof','evaluated_utc'];
  radarWriteAuditSnapshot_(radar,'Vierpuntscontrole',header,rows);
  var count={};
  rows.forEach(function (row) {count[row[8]]=(count[row[8]] || 0)+1;});
  return {status:'provisional_not_approved',checked:rows.length,decisions:count};
}


/**
 * Every candidate receives four independent fail-closed gate outcomes.
 * Public dates and matching titles are discovery evidence, not a final
 * employer-attested original posting date or job-specific candidate fit.
 * Never promote this audit to 'verified' or write to Vacatures.
 */
function radarFourGateRows_(rows,activeSources,activeEvidence,atMs) {
  var active = {};
  (activeSources || []).forEach(function (s) { active[s.id] = true; });
  var supported = (activeEvidence || []).filter(function (ev) {
    return String(ev.active || '').toLowerCase() === 'true' &&
      ['high','medium'].indexOf(String(ev.confidence || '').toLowerCase()) !== -1;
  });
  var skills = [
    {term:/\b(wordpress|woocommerce|elementor|gutenberg|acf|php)\b/i,
      proof:/\b(wordpress|woocommerce|elementor|gutenberg|acf|php)\b/i},
    {term:/\b(front.?end|web\s?develop|html|css|javascript|react|vue)\b/i,
      proof:/\b(front.?end|html|css|javascript|react|vue|web development)\b/i},
    {term:/\b(web\s?design|web\s?ux|web\s?ui|figma|webflow|shopify)\b/i,
      proof:/\b(web\s?design|ux|ui|figma|webflow|shopify)\b/i}
  ];
  return (rows || []).filter(function (row) { return !!row[0]; }).map(function (row) {
    var id = String(row[3] || ''),url = String(row[7] || '');
    var status = String(row[10] || ''),signal = String(row[14] || '');
    var manual = signal.indexOf('AUTO_') !== 0;
    var latestMs = Date.parse(String(row[13] || ''));
    var fresh = isFinite(latestMs) && atMs >= latestMs && atMs-latestMs <= 48*3600000;
    var official = 'ONBEWEZEN',date = 'ONBEWEZEN',nl = 'ONBEWEZEN';
    var role = 'PROFIELMATCH_ONBEWEZEN',decision = 'ONZEKER';
    var reason = [];
    var isActive = !!active[id];
    if (!isActive) {
      official = 'BRON_NIET_ACTIEF';
      decision = 'NIET_SELECTEREN';
      reason.push('Bron is niet actief in canoniek Register');
    } else if (!radarVerificationAllowed_(url,id,activeSources)) {
      official = 'GEEN_OFFICIELE_VACATURELINK';
      reason.push('Geen exact aangetoonde werkgever/ATS-vacaturepagina');
    } else {
      official = 'OFFICIELE_HOST_TOEGESTAAN';
      reason.push('Host alleen is geen bewijs van actieve exacte vacature');
    }
    if (isActive && radarVerificationAllowed_(url,id,activeSources) &&
        fresh && signal === 'AUTO_EVIDENCE_READY_REVIEW' && !manual) {
      official = 'PAGINA_VOORBEWIJS';
      date = 'DATEPOSTED_VOORBEWIJS';
      nl = 'REMOTE_NL_VOORBEWIJS';
      reason.push('JobPosting zegt recent en NL; oorspronkelijke datum en werktoelating nog onafhankelijk bevestigen');
    }
    if (status === 'historical_review' || signal === 'Buiten 7 dagen op bronhint' ||
        signal === 'AUTO_OLDER_DATE_REVIEW') {
      date = 'BRONHINT_TE_OUD';
      decision = 'NIET_SELECTEREN';
      reason.push('Datum ouder dan live leeftijdsgrens volgens eerdere controle');
    }
    if (status === 'geography_restricted_review' || signal === 'Buiten NL') {
      nl = 'BUITEN_NEDERLAND';
      decision = 'NIET_SELECTEREN';
      reason.push('Bestaande bronbeoordeling sluit NL uit');
    }
    if (/^excluded_/.test(status) || status === 'project_lead_review' ||
        status === 'closed_official' || status === 'existing_register_role_review') {
      decision = 'NIET_SELECTEREN';
      reason.push('Bestaande uitsluiting, gesloten vacature of sollicitatiehistorie');
    }
    if (status === 'role_scope_unverified_review' || signal === 'Onvoldoende functiematch' ||
        signal === 'AUTO_ROLE_CONFLICT_REVIEW' || signal === 'AUTO_DUTIES_REVIEW') {
      role = 'FUNCTIETAKEN_NIET_PASSEND';
      decision = 'NIET_SELECTEREN';
      reason.push('Functietaken sluiten niet aantoonbaar aan op profiel');
    } else {
      var text = String(row[6] || '') + ' ' + String(row[12] || '');
      var matching = supported.filter(function (ev) {
        return skills.some(function (skill) {
          return skill.term.test(text) && skill.proof.test(String(ev.claim || ''));
        });
      });
      if (matching.length) {
        role = 'PROFIELBEWIJS_VOORLOPIG';
        reason.push('Actief kandidaatbewijs: ' + matching.slice(0,3).map(function (ev) {
          return ev.evidence_id;
        }).join(', '));
      } else {
        reason.push('Geen bevestigd profielbewijs voor specifieke functietaken');
      }
    }
    if (decision === 'ONZEKER') reason.push('Nog niet alle vier harde gates onafhankelijk bevestigd');
    return [row[0],id,url,official,date,nl,role,decision,reason.join(' | '),
      new Date(atMs).toISOString()].map(radarSafeCell_);
  });
}

function radarFourGateAudit_(register,radar,nowMs) {
  var leads = radarRecordMap_(radarTab_(radar,'Bronvondsten'));
  if (RADAR_LEAD_COLUMNS.some(function (name,i) {return leads.header[i] !== name;})) {
    throw new Error('Candidate gate source schema changed');
  }
  var evidence = radarRecordMap_(radarTab_(register,'CandidateEvidence'));
  var expected = ['evidence_id','claim','confidence','active'];
  if (expected.some(function (name) {return evidence.names[name] == null;})) {
    throw new Error('CandidateEvidence evidence fields missing');
  }
  var activeEvidence = evidence.values.map(function (row) {
    return {
      evidence_id:row[evidence.names.evidence_id],
      claim:row[evidence.names.claim],
      confidence:row[evidence.names.confidence],
      active:row[evidence.names.active]
    };
  });
  var rows = radarFourGateRows_(leads.values,radarPublicSources_(register),
    activeEvidence,nowMs);
  var header = ['candidate_key','source_id','candidate_url',
    'official_source_gate','original_date_gate','remote_nl_gate',
    'candidate_profile_gate','final_selection','missing_evidence','checked_utc'];
  radarWriteAuditSnapshot_(radar,'Verificatiegates',header,rows);
  var counts = {};
  rows.forEach(function (r) { counts[r[7]] = (counts[r[7]] || 0) + 1; });
  return {status:'fail_closed',count:rows.length,outcomes:counts};
}

function radarCandidateAssessment_(register,radar,nowMs) {
  var mapped = radarRecordMap_(radarTab_(radar,'Bronvondsten'));
  var columns = ['Hercontrole (UTC)','Uitkomst hercontrole',
    'Bewijs en resterende onzekerheid','Gecontroleerde URL'];
  if (RADAR_LEAD_COLUMNS.some(function (col,i) {return mapped.header[i] !== col;}) ||
      columns.some(function (col,i) {return mapped.header[13+i] !== col;})) {
    throw new Error('Bronvondsten audit source columns changed');
  }
  var at = new Date(nowMs).toISOString();
  var rows = radarCandidateAssessmentRows_(mapped.values,radarPublicSources_(register),at);
  var header = ['candidate_key','source_id','title','candidate_url',
    'existing_review_status','automatic_triage_only','missing_evidence_or_next_step',
    'existing_page_signal','last_page_review_utc','triage_utc'];
  radarWriteAuditSnapshot_(radar,'Kandidaatbeoordeling',header,rows);
  var counts = {};
  rows.forEach(function (row) {counts[row[5]] = (counts[row[5]] || 0) + 1;});
  return {status:'provisional_only',count:rows.length,triage:counts};
}

// The 13 GitHub-delegated families are not covered by GitHub HTTP checks.
// Report individual APPROVED Apps Script feed accounts using actual success,
// failure and Retry-After properties; old success is never current success.
function radarFastlaneAuditRows_(specs, props, nowMs) {
  return (specs || []).map(function (spec) {
    var due = radarSourceDue_(spec,nowMs,props);
    var success = Number(props.getProperty(due.key) || 0);
    var failure = Number(props.getProperty(due.failAtKey) || 0);
    var failCount = Math.max(0,Math.min(10,Number(props.getProperty(due.failCountKey) || 0)));
    var backoff = failCount ? Math.min(240,15*Math.pow(2,Math.min(5,failCount-1)))*60000 : 0;
    var retry = Math.max(Number(props.getProperty(due.retryAtKey) || 0),
      failCount && failure ? failure + backoff : 0);
    var state = 'GEEN_BEWEZEN_SUCCES';
    if (due.coolingDown) state = 'WACHTTIJD';
    else if (failure && failure >= success) state = 'BRONFOUT';
    else if (success && nowMs-success <= 48*3600000) state = 'RECENT_SUCCES';
    else if (success) state = 'OUD_SUCCES';
    var seenCount = spec.source_id === 'workable' ?
      String(props.getProperty('RADAR_SOURCE_OBSERVATIONS_workable_' + spec.account) || '') : '';
    return [
      spec.source_id,String(spec.account || ''),String(spec.adapter || ''),
      state,success ? new Date(success).toISOString() : '',
      failure ? new Date(failure).toISOString() : '',
      due.coolingDown ? new Date(retry).toISOString() : '',
      seenCount,new Date(nowMs).toISOString()
    ].map(radarSafeCell_);
  });
}

function radarFastlaneAudit_(radar,specs,props,nowMs) {
  var rows = radarFastlaneAuditRows_(specs,props,nowMs);
  var header = ['source_id','account','adapter','apps_script_status',
    'last_real_success_utc','last_real_failure_utc','retry_not_before_utc',
    'last_workable_observations','audit_utc'];
  radarWriteAuditSnapshot_(radar,'Snelle bronstatus',header,rows);
  var counts = {};
  rows.forEach(function (row) {counts[row[3]] = (counts[row[3]] || 0) + 1;});
  return {status:'account_level_evidence',sources:rows.length,health:counts};
}

function radarSourceDue_(spec, nowMs, properties) {
  // Public aggregators update slowly; avoid repeated polling and wasted quota.
  var cadenceMinutes = ({
    'himalayas': 1440, 'remotive': 1440,
    'jobicy': 120, 'remoteok': 60, 'weworkremotely': 60,
    'wordpressjobs': 60, 'smartrecruiters': 60, 'teamtailor': 60
  })[spec.adapter] || 15;
  var key = 'RADAR_SOURCE_SUCCESS_' + spec.source_id + '_' + spec.account;
  var failAtKey = 'RADAR_SOURCE_FAILURE_AT_' + spec.source_id + '_' + spec.account;
  var failCountKey = 'RADAR_SOURCE_FAILURE_COUNT_' + spec.source_id + '_' + spec.account;
  var retryAtKey = 'RADAR_SOURCE_RETRY_AT_' + spec.source_id + '_' + spec.account;
  var last = Number(properties.getProperty(key) || 0);
  var lastFailed = Number(properties.getProperty(failAtKey) || 0);
  var failCount = Math.max(0, Math.min(10, Number(properties.getProperty(failCountKey) || 0)));
  // Exponential backoff up to 4 h for failed feeds; never hot-loop a
  // repeatedly blocked/429 provider. The next healthy run resets the streak.
  var backoff = failCount ? Math.min(240, 15 * Math.pow(2, Math.min(5, failCount - 1))) : 0;
  var retryAt = Number(properties.getProperty(retryAtKey) || 0);
  var coolingDown = retryAt > nowMs ||
    !!(failCount && lastFailed && nowMs - lastFailed < backoff * 60000);
  return {
    key: key, failAtKey: failAtKey, failCountKey: failCountKey, retryAtKey: retryAtKey,
    coolingDown: coolingDown,
    ready: (!last || nowMs - last >= cadenceMinutes * 60000) && !coolingDown
  };
}

function radarRunStatus_(dueCount, failureCount, coolingDownCount) {
  if (failureCount) return 'degraded_source_failures';
  if (coolingDownCount) return 'degraded_source_cooldown';
  return dueCount === 0 ? 'idle_no_sources_due' : 'ok';
}


// Read-only observability for the two approved Workable sources.
// Never override Retry-After or a source's exponential backoff.
function radarWorkableHealth_(properties, nowMs) {
  return ['awesomemotive', 'humanmade'].map(function (account) {
    var spec = {adapter: 'workable', source_id: 'workable', account: account};
    var state = radarSourceDue_(spec, nowMs, properties);
    var lastSuccess = Number(properties.getProperty(state.key) || 0);
    var lastFailure = Number(properties.getProperty(state.failAtKey) || 0);
    var failCount = Math.max(0, Math.min(10,
      Number(properties.getProperty(state.failCountKey) || 0)));
    var backoffMs = failCount ?
      Math.min(240, 15 * Math.pow(2, Math.min(5, failCount - 1))) * 60000 : 0;
    var nextRetry = Math.max(Number(properties.getProperty(state.retryAtKey) || 0),
      lastFailure && failCount ? lastFailure + backoffMs : 0);
    var lastError = String(properties.getProperty('RADAR_SOURCE_ERROR_workable_' + account) || '');
    var observations = Number(properties.getProperty('RADAR_SOURCE_OBSERVATIONS_workable_' + account) || 0);
    var message;
    if (lastSuccess && lastSuccess > lastFailure) {
      message = 'SUCCES ' + new Date(lastSuccess).toISOString() +
        ' | ingelezen: ' + observations;
    } else if (lastFailure) {
      message = 'FOUT ' + new Date(lastFailure).toISOString() +
        ' | ' + (lastError || 'Details nog niet gelogd');
    } else {
      message = 'Nog geen succesvolle Apps Script-opvraag bekend';
    }
    if (state.coolingDown) {
      message += ' | herstart niet eerder dan ' + new Date(nextRetry).toISOString();
    }
    return ['Workable / ' + account, message];
  });
}

function radarProductionId_(id, config) {
  var value = String(id || '').trim();
  var prefixes = String(config.nonproduction_vacancy_id_prefixes || 'test:,history:')
    .split(',').map(function (prefix) { return prefix.trim().toLowerCase(); }).filter(Boolean);
  return value && !prefixes.some(function (prefix) {
    return value.toLowerCase().indexOf(prefix) === 0;
  }) ? value : '';
}

function radarApplicationMetrics_(register, config) {
  config = config || {};
  var ready = new Set(), submitted = new Set(), interviews = new Set(), closed = new Set();
  var applications = radarRecordMap_(radarTab_(register, 'Applications'));
  applications.values.forEach(function (row) {
    var id = radarProductionId_(row[applications.names.vacancy_id], config);
    if (!id) return;
    var status = String(row[applications.names.status] || '').trim().toLowerCase();
    if (status === 'prepared_cv_ready') ready.add(id);
    if (status === 'submitted' || status === 'applied') submitted.add(id);
    if (status === 'interview') interviews.add(id);
    if (['closed', 'rejected', 'declined', 'withdrawn'].indexOf(status) !== -1) closed.add(id);
  });
  var events = radarRecordMap_(radarTab_(register, 'ApplicationEvents'));
  var replies = new Set();
  events.values.forEach(function (row) {
    var id = radarProductionId_(row[events.names.vacancy_id], config);
    if (!id) return;
    var type = String(row[events.names.event_type] || '').trim().toLowerCase();
    if (type === 'submitted') submitted.add(id);
    if (type === 'interview') interviews.add(id);
    var eventId = String(row[events.names.event_id] || '');
    if (type === 'employer_reply' && eventId) replies.add(eventId);
  });
  var vacancies = radarRecordMap_(radarTab_(register, 'Vacatures'));
  var closedVacancies = new Set();
  vacancies.values.forEach(function (row) {
    var id = radarProductionId_(row[vacancies.names.vacancy_id], config);
    if (id && String(row[vacancies.names.status] || '').trim().toLowerCase() === 'closed') {
      closedVacancies.add(id);
    }
  });
  return {
    readyPackages: ready.size,
    submitted: submitted.size,
    replies: replies.size,
    interviews: interviews.size,
    closedOrRejected: closed.size,
    closedVacancies: closedVacancies.size
  };
}

// A shared status writer for scheduled and on-demand evidence-only checks.
function radarUpdateVerificationDashboard_(dashboard, verification, mode) {
  var v = verification || {};
  dashboard.getRange('A59:B63').setValues([
    ['Hercontrole (automatisch/op aanvraag)',String(mode || 'automatisch') + ': ' + String(v.status || 'onbekend')],
    ['Kandidaten herbeoordeeld (laatste run)',v.updated || 0],
    ['Officiele pagina-opvragen (laatste run)',v.requests || 0],
    ['Volledige voorbewijssignalen (nog niet definitief)',v.evidenceReady || 0],
    ['Bronblokkades (laatste hercontrole)',v.blocked || 0]
  ]);
}

function radarUpdateDashboard_(radar, active, run, applicationMetrics) {
  var dashboard = radar.getSheetByName('Dashboard');
  if (!dashboard) return;
  dashboard.getRange('B3').setValue(active ?
    (run && /^(?:30m_trigger_migrated|30m_already_configured)$/.test(run.triggerState || '') ?
      'Actief - Google Apps Script iedere 30 minuten' :
      'Actief - triggerinterval nog te verifieren') :
    'Uitgeschakeld - nog geen automatische trigger');
  if (run) {
    dashboard.getRange('A10').setValue('Laatste uitvoering (UTC)');
    dashboard.getRange('B10').setValue(run.at);
    // An idle trigger is not a source scan. Keep the last real round's counts.
    if (run.attemptedSources > 0 || (run.publicSources && run.publicSources.attempted > 0)) {
      dashboard.getRange('B11').setValue(run.attemptedSources);
      dashboard.getRange('B12').setValue(run.failedSources);
      dashboard.getRange('B13').setValue(run.newLeads);
      dashboard.getRange('B14').setValue(run.inspected);
      dashboard.getRange('B16').setValue(run.alertCandidates || 0);
      var problemSources = run.failedAccounts || [];
      dashboard.getRange('B17').setValue(problemSources.join(', ') || '-');
      dashboard.getRange('B20').setValue(run.lastSourceFetchAt || 'Nog geen broncontrole');
      dashboard.getRange('B22').setValue(run.dueSources);
    }
    var statusText = {
      idle_no_sources_due: 'Geen bronnen aan de beurt bij deze uitvoering',
      public_partial: 'Onvolledig - niet alle actieve bronnen gecontroleerd',
      public_restricted: 'Beperkt - openbare bronnen blokkeren verzoeken',
      degraded_source_cooldown: 'Probleem - bron(nen) wachten op herstart na fout',
      degraded_source_failures: 'Probleem - een of meer broncontroles faalden'
    }[run.status] || run.status;
    dashboard.getRange('B19').setValue(statusText);
    dashboard.getRange('B21').setValue(run.configuredSources);
    if (run.publicSources) {
      dashboard.getRange('A52:B58').setValues([
        ['Geregistreerde actieve bronnen',run.publicSources.total],
        ['Openbare bron-URL checks',run.publicSources.attempted],
        ['Niet binnen budget verwerkt',run.publicSources.pending],
        ['Openbare bronfouten / beperkte toegang',run.publicSources.errors],
        ['Google publieke zoekroute',run.publicSources.googleStatus],
        ['Javascript-browserpagina\'s',run.publicSources.browserStatus || 'Geen browserdekking bevestigd'],
        ['30-minuten trigger',run.triggerState || 'onbekend']
      ]);
    }
    if (run.verification) {
      radarUpdateVerificationDashboard_(dashboard,run.verification,'automatisch');
    }
    if (run.githubFallback) {
      dashboard.getRange('A64:B65').setValues([
        ['GitHub fallback via bestaande Apps Script-trigger',run.githubFallback.status],
        ['Laatste GitHub fallback-dispatch (UTC)',run.githubFallback.at || 'Geen nieuwe dispatch']
      ]);
    }
    if (Array.isArray(run.workableHealth)) {
      dashboard.getRange('A50:B51').setValues(run.workableHealth);
    }
    dashboard.getRange('A23').setValue('Sollicitatiepakketten klaar');
    dashboard.getRange('A24').setValue('Ingediende sollicitaties');
    dashboard.getRange('A25').setValue('Werkgeversreacties');
    dashboard.getRange('A26').setValue('Sollicitaties met gesprek');
    dashboard.getRange('A27').setValue('Afgesloten of afgewezen sollicitaties');
    var metrics = applicationMetrics || {};
    dashboard.getRange('B23').setValue(metrics.readyPackages || 0);
    dashboard.getRange('B24').setValue(metrics.submitted || 0);
    dashboard.getRange('B25').setValue(metrics.replies || 0);
    dashboard.getRange('B26').setValue(metrics.interviews || 0);
    dashboard.getRange('B27').setValue(metrics.closedOrRejected || 0);
    dashboard.getRange('A28:B34').setValues([
      ['Laatste succesvolle broncontrole (UTC)', run.lastSourceSuccessAt || 'Nog niet gemeten'],
      ['Geslaagde bronnen bij laatste bronronde', run.attemptedSources > 0 ?
        run.attemptedSources - run.failedSources : dashboard.getRange('B29').getValue()],
      ['Laatste automatische uitvoering (UTC)', run.lastTriggerAt || 'Nog niet gemeten'],
      ['Bronnen in wachttijd', (run.coolingDownSources || []).join(', ') || '-'],
      ['Oudere leads volgens bronhint', run.historicalLeads || 0],
      ['Gesloten vacatures in Register', metrics.closedVacancies || 0],
      ['Type laatste uitvoering', run.triggered ? 'Automatisch' : 'Handmatig']
    ]);
  }
}

// One-time migration for stale cooldowns caused by the former Workable 302 API.
// Only the two verified direct-widget sources are reset. Subsequent real
// HTTP failures immediately regain normal bounded backoff.
function radarMigrateWorkableDirectEndpoint_(specs, props) {
  var marker = 'VACATURE_RADAR_WORKABLE_DIRECT_V1';
  if (props.getProperty(marker) === 'done') return false;
  specs.forEach(function (spec) {
    if (spec.adapter !== 'workable' ||
        ['awesomemotive', 'humanmade'].indexOf(spec.account) === -1) return;
    var prefix = spec.source_id + '_' + spec.account;
    props.deleteProperty('RADAR_SOURCE_FAILURE_AT_' + prefix);
    props.deleteProperty('RADAR_SOURCE_FAILURE_COUNT_' + prefix);
    props.deleteProperty('RADAR_SOURCE_RETRY_AT_' + prefix);
  });
  props.setProperty(marker, 'done');
  return true;
}

/**
 * GitHub scan fallback via the EXISTING 30-minute Apps Script clock trigger.
 * No Cloudflare, no added trigger, and no user/applicant data sent to GitHub.
 * Enable only after placing a repo-scoped Actions:write token in the bound
 * project's Script Properties; do not put secrets in this repository/Sheets.
 */
function radarGithubDispatchFallback_(props, nowMs) {
  if (String(props.getProperty('VACATURE_RADAR_GITHUB_FALLBACK_ENABLED') || '') !== 'true') {
    return {status:'disabled'};
  }
  var token = String(props.getProperty('VACATURE_RADAR_GITHUB_ACTIONS_TOKEN') || '').trim();
  if (!token) return {status:'missing_scoped_token'};
  var last = Number(props.getProperty('VACATURE_RADAR_GITHUB_LAST_DISPATCH_AT') || 0);
  if (last > 0 && nowMs - last < 42 * 60 * 1000) {
    return {status:'recent_fallback_dispatch'};
  }
  var base = 'https://api.github.com/repos/Yolol100/vacature-engine/actions/workflows/425926899';
  var headers = {
    Accept:'application/vnd.github+json',
    Authorization:'Bearer ' + token,
    'X-GitHub-Api-Version':'2022-11-28'
  };
  try {
    // Abort on API errors instead of blind dispatch; never retry 401/403/429.
    var response = UrlFetchApp.fetch(base + '/runs?per_page=12', {
      headers:headers,muteHttpExceptions:true,followRedirects:false
    });
    if (response.getResponseCode() !== 200) {
      return {status:'github_run_check_http_' + response.getResponseCode()};
    }
    var body = JSON.parse(response.getContentText());
    if (!Array.isArray(body.workflow_runs)) return {status:'github_run_schema_changed'};
    var recent = body.workflow_runs.some(function (run) {
      var timeMs = Date.parse(String(run.created_at || ''));
      return run.workflow_id === 425926899 &&
        run.head_branch === 'main' &&
        isFinite(timeMs) && timeMs <= nowMs + 5 * 60 * 1000 &&
        nowMs - timeMs < 42 * 60 * 1000;
    });
    if (recent) return {status:'recent_github_run'};
    // The public snapshot can be fresher than the list of workflow runs.
    var snapshot = Date.parse(String(props.getProperty('VACATURE_RADAR_LAST_PUBLIC_GENERATED_AT') || ''));
    if (isFinite(snapshot) && snapshot <= nowMs + 5 * 60 * 1000 &&
        nowMs - snapshot < 42 * 60 * 1000) return {status:'recent_public_snapshot'};
    var dispatch = UrlFetchApp.fetch(base + '/dispatches', {
      method:'post',contentType:'application/json',
      payload:JSON.stringify({ref:'main',inputs:{mode:'full'}}),
      headers:headers,muteHttpExceptions:true,followRedirects:false
    });
    var status = dispatch.getResponseCode();
    if (status !== 204 && status !== 200) return {status:'dispatch_http_' + status};
    props.setProperty('VACATURE_RADAR_GITHUB_LAST_DISPATCH_AT',String(nowMs));
    return {status:'dispatch_accepted',at:new Date(nowMs).toISOString()};
  } catch (error) {
    // Never return/log the exception body, which might contain auth context.
    return {status:'github_api_unavailable'};
  }
}

function runVacatureRadar(event) {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(2000)) return {status: 'busy'};
  try {
    var started = Date.now();
    var register = SpreadsheetApp.openById(VACATURE_RADAR.registerId);
    var radar = SpreadsheetApp.openById(VACATURE_RADAR.radarId);
    var config = radarConfig_(register).config;
    // Fail closed on policy drift: the skill and the live Register require NL-only.
    if (String(config.allowed_work_locations || '').trim().toUpperCase() !== 'NL' ||
        String(config.remote_scope || '').trim().toLowerCase() !== 'worldwide') {
      throw new Error('Regional policy drift: worldwide discovery, NL execution required');
    }
    if (String(config.allowed_listing_languages || '').replace(/\s/g, '').toLowerCase() !== 'nl,en') {
      throw new Error('Language policy drift: NL and EN listings only');
    }
    if ([VACATURE_RADAR.allowedSchedule, VACATURE_RADAR.legacySchedule]
        .indexOf(config.ingestion_schedule) === -1) {
      return {status: 'disabled_by_live_config', schedule: config.ingestion_schedule};
    }
    var activeIds = radarSources_(register);
    var fullMode = config.ingestion_schedule === VACATURE_RADAR.allowedSchedule;
    var permittedFamily = String(config.target_role_families || '').split(',');
    var sourceFile = JSON.parse(radarHttp_(VACATURE_RADAR.specsUrl));
    if (!Array.isArray(sourceFile)) throw new Error('Approved source specification format changed');
    var sourceSpecs = sourceFile.filter(function (spec) {
      var extra = (spec.options || {}).registry_source_id;
      var listingLang = String(spec.listing_language || '').toLowerCase();
      return !!activeIds[spec.source_id] && (!extra || !!activeIds[extra]) &&
        (!listingLang || listingLang === 'nl' || listingLang === 'en') && !!radarSpecUrl_(spec);
    });
    var leads = radarTab_(radar, 'Bronvondsten');
    var mapped = radarRecordMap_(leads);
    if (RADAR_LEAD_COLUMNS.some(function (x, i) { return mapped.header[i] !== x; })) {
      throw new Error('Bronvondsten columns differ from approved schema');
    }
    var oldKeys = {}, known = radarKnownUrls_(register, radar);
    mapped.values.forEach(function (row) {
      if (row[0]) oldKeys[String(row[0])] = true;
      var url = radarNormalizeUrl_(String(row[7] || ''));
      if (url && !radarSharedCareersUrl_(url)) known[url] = true;
    });
    var now = new Date().toISOString();
    var additions = [], alerts = [], attempts = 0, failures = 0, inspected = 0;
    var reviewCounts = {}, failedAccounts = [];
    var props = PropertiesService.getScriptProperties();
    var triggerState = fullMode ? 'manual_interval_unverified' : 'legacy_15m';
    if (fullMode && event && event.triggerUid) {
      try { triggerState = radarEnsure30MinuteTrigger_(props); }
      catch (triggerError) {
        triggerState = 'migration_blocked';
        console.warn('30-minute trigger migration failed: ' + String(triggerError).slice(0,140));
      }
    } else if (fullMode) {
      // No synthetic 'legacy_15m' on a manual run: the actual UI trigger
      // was independently verified as Every 30 minutes on 2026-11-21.
      try { triggerState = radarManualTriggerState_(props); }
      catch (readError) { console.warn('Trigger read-only inspection unavailable'); }
    }
    radarMigrateWorkableDirectEndpoint_(sourceSpecs, props);
    var sourceReadiness = sourceSpecs.map(function (spec) {
      return {spec: spec, state: radarSourceDue_(spec, started, props)};
    });
    var coolingDownSources = sourceReadiness.filter(function (entry) {
      return entry.state.coolingDown;
    }).map(function (entry) {
      return String(entry.spec.source_id) + '/' + String(entry.spec.account);
    });
    var sourceDue = sourceReadiness.filter(function (entry) {
      return entry.state.ready;
    }).map(function (entry) { return entry.spec; });
    var cursor = Math.max(0, Number(props.getProperty('VACATURE_RADAR_CURSOR') || 0) || 0);
    if (sourceDue.length) {
      cursor = cursor % sourceDue.length;
      sourceDue = sourceDue.slice(cursor).concat(sourceDue.slice(0, cursor));
    }
    // Reserve verification time before slow feed and public-worker requests.
    // Existing candidates are checked first; newly added rows are eligible
    // for review on the next normal 30-minute run.
    var verification = {status:'disabled_by_live_config',considered:0,requests:0,
      updated:0,evidenceReady:0,blocked:0,manualPreserved:0};
    if (fullMode) {
      try {verification = radarVerifyExistingCandidates_(register,radar,config,started,props);}
      catch (verifyError) {
        console.warn('Non-destructive automatic candidate review failed: ' +
          String(verifyError && verifyError.message || verifyError).slice(0,130));
        verification = {status:'error_preserved_data',considered:0,requests:0,
          updated:0,evidenceReady:0,blocked:0,manualPreserved:0};
      }
    }
    // This is independent of the broken GitHub-native schedule.
    // It reuses this same clock trigger and lock; no extra scheduled task.
    var githubFallback = {status:'manual_run_not_dispatched'};
    if (fullMode && event && event.triggerUid &&
        Date.now() - started < VACATURE_RADAR.maxRuntimeMs - 30000) {
      githubFallback = radarGithubDispatchFallback_(props,Date.now());
    }
    for (var i = 0; i < sourceDue.length; i++) {
      if (attempts >= VACATURE_RADAR.maxRequests ||
          Date.now() - started > VACATURE_RADAR.maxRuntimeMs) break;
      var spec = sourceDue[i];
      attempts++;
      try {
        var observations = radarCandidates_(spec, radarFetchSource_(spec));
        inspected += observations.length;
        console.info('Source succeeded: ' + spec.source_id + '/' +
          spec.account + ' (' + observations.length + ' observations)');
        var successKeys = radarSourceDue_(spec, started, props);
        props.setProperty(successKeys.key, String(started));
        props.setProperty(successKeys.failAtKey, '0');
        props.setProperty(successKeys.failCountKey, '0');
        props.deleteProperty(successKeys.retryAtKey);
        if (spec.adapter === 'workable' &&
            ['awesomemotive', 'humanmade'].indexOf(spec.account) !== -1) {
          props.deleteProperty('RADAR_SOURCE_ERROR_workable_' + spec.account);
          props.setProperty('RADAR_SOURCE_OBSERVATIONS_workable_' + spec.account,
            String(observations.length));
        }
        for (var j = 0; j < observations.length; j++) {
          var row = observations[j];
          if (!radarRelevant_(row.title, row.description, permittedFamily)) continue;
          var key = radarObservationKey_(spec, row);
          if (!key) continue;
          // Normalise first: tracking and trailing slashes must not create repeats.
          var normalizedUrl = radarNormalizeUrl_(row.url);
          var sharedListing = radarSharedCareersUrl_(row.url);
          if (oldKeys[key] || (!sharedListing && known[normalizedUrl])) continue;
          oldKeys[key] = true;
          if (!sharedListing) known[normalizedUrl] = true;
          var review = radarReview_(row, config, started);
          reviewCounts[review.status] = (reviewCounts[review.status] || 0) + 1;
          var saved = [
            key, now, now, row.sourceId, row.jobId, row.employer, row.title,
            row.url, row.publishedHint, row.location, review.status,
            row.sourceType, row.note + '; ' + review.reason
          ].map(radarSafeCell_);
          additions.push(saved);
          if (review.alert) alerts.push(saved);
          if (additions.length >= VACATURE_RADAR.maxNewRows) break;
        }
      } catch (error) {
        failures++;
        failedAccounts.push(String(spec.source_id) + '/' + String(spec.account));
        var failKeys = radarSourceDue_(spec, started, props);
        var count = Math.min(10, Number(props.getProperty(failKeys.failCountKey) || 0) + 1);
        props.setProperty(failKeys.failAtKey, String(Date.now()));
        if (error && error.retryAt > Date.now()) {
          props.setProperty(failKeys.retryAtKey, String(error.retryAt));
        }
        props.setProperty(failKeys.failCountKey, String(count));
        if (spec.adapter === 'workable' &&
            ['awesomemotive', 'humanmade'].indexOf(spec.account) !== -1) {
          props.setProperty('RADAR_SOURCE_ERROR_workable_' + spec.account,
            String(error && error.message || error).slice(0, 120));
        }
        console.warn('Source failed: ' + String(spec.source_id) + '/' +
          String(spec.account) +
          ' (' + String(error && error.message || error).slice(0, 120) + ')');
      }
      if (additions.length >= VACATURE_RADAR.maxNewRows) break;
    }
    var publicSources = null;
    if (fullMode) {
      // Heavy browser work is safely performed by GitHub Actions on a separate
      // runner and published as public-only data. This Apps Script imports
      // candidates and source evidence in one bounded JSON request.
      try {
        var worker = radarWorkerImport_(register,radar,activeIds,known,
          oldKeys,permittedFamily,config,started);
        additions = additions.concat(worker.added).slice(0,VACATURE_RADAR.maxNewRows);
        publicSources = {total:worker.total,attempted:worker.attempted,
          delegated:worker.delegated,errors:worker.errors,pending:worker.pending,candidates:worker.candidates,
          googleStatus:worker.googleStatus,browserStatus:worker.browserStatus,
          generatedAt:worker.generatedAt};
        var published = Date.parse(String(worker.generatedAt || ''));
        if (isFinite(published) && published <= Date.now() + 5 * 60 * 1000) {
          props.setProperty('VACATURE_RADAR_LAST_PUBLIC_GENERATED_AT',String(worker.generatedAt));
        }
      } catch (workerError) {
        console.warn('Public browser worker unavailable or stale; safe feeds continue: ' +
          String(workerError && workerError.message || workerError).slice(0,150));
        publicSources = {total:Object.keys(activeIds).length,attempted:0,
          errors:0,pending:Object.keys(activeIds).length,candidates:0,
          googleStatus:'worker_unavailable_or_stale',
          browserStatus:'No confirmed browser coverage'};
      }
    }
    // Move the cursor past the attempted segment, even if a source failed.
    if (sourceDue.length) {
      props.setProperty('VACATURE_RADAR_CURSOR',
        String((cursor + attempts) % sourceDue.length));
    }
    if (additions.length) {
      var needed = leads.getLastRow() + additions.length;
      if (needed > leads.getMaxRows()) {
        leads.insertRowsAfter(leads.getMaxRows(), needed - leads.getMaxRows());
      }
      leads.getRange(leads.getLastRow() + 1, 1, additions.length, RADAR_LEAD_COLUMNS.length)
        .setValues(additions);
      SpreadsheetApp.flush();
      var email = String(props.getProperty('VACATURE_RADAR_ALERT_EMAIL') ||
        Session.getEffectiveUser().getEmail() || '').trim();
      if (alerts.length && email && /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
        var summary = alerts.slice(0, 20).map(function (row) {
          return row[5] + ' - ' + row[6] + '\n' + row[7];
        }).join('\n\n');
        try {
          MailApp.sendEmail({
            to: email,
            subject: 'Nieuwe actuele remote-vacaturekandidaten: ' + alerts.length,
            body: 'Nog NIET geverifieerd of sollicitatieklaar.\n\n' + summary +
              '\n\nControleer originele datum, remote vanuit Nederland, talen en employer-ATS.' +
              '\nRadar: https://docs.google.com/spreadsheets/d/' + VACATURE_RADAR.radarId
          });
        } catch (error) {
          console.warn('Notification delivery failed (leads preserved): ' +
            String(error && error.message || error).slice(0, 140));
        }
      }
    }
    if (attempts) props.setProperty('VACATURE_RADAR_LAST_SOURCE_FETCH_AT', now);
    if (attempts > failures) props.setProperty('VACATURE_RADAR_LAST_SOURCE_SUCCESS_AT', now);
    var triggered = !!(event && event.triggerUid);
    if (triggered) props.setProperty('VACATURE_RADAR_LAST_TRIGGER_AT', now);
    var historicalLeads = mapped.values.concat(additions).filter(function (row) {
      return row[10] === 'historical_review';
    }).length;
    var result = {
      status: fullMode && publicSources && publicSources.pending > 0 ? 'public_partial' :
        fullMode && publicSources && publicSources.errors > 0 ? 'public_restricted' :
        radarRunStatus_(sourceDue.length, failures, coolingDownSources.length),
      newLeads: additions.length,
      inspected: inspected, attemptedSources: attempts, failedSources: failures,
      configuredSources: sourceSpecs.length, dueSources: sourceDue.length,
      publicSources: publicSources,verification:verification,githubFallback:githubFallback,triggerState:triggerState,
      coolingDownSources: coolingDownSources,
      workableHealth: radarWorkableHealth_(props, started),
      lastSourceFetchAt: props.getProperty('VACATURE_RADAR_LAST_SOURCE_FETCH_AT') || '',
      lastSourceSuccessAt: props.getProperty('VACATURE_RADAR_LAST_SOURCE_SUCCESS_AT') || '',
      lastTriggerAt: props.getProperty('VACATURE_RADAR_LAST_TRIGGER_AT') || '',
      triggered: triggered, historicalLeads: historicalLeads,
      alertCandidates: alerts.length, reviewCounts: reviewCounts,
      failedAccounts: failedAccounts,
      incomplete: attempts < sourceDue.length, at: now
    };
    // All existing candidates receive an automatically refreshed metadata triage.
    // These are derived reports only: never verified candidates or submissions.
    try { result.candidateAudit = radarCandidateAssessment_(register,radar,Date.now()); }
    catch (assessmentError) {
      console.warn('Candidate audit unavailable; original leads preserved: ' +
        String(assessmentError && assessmentError.message || assessmentError).slice(0,120));
      result.candidateAudit = {status:'error_preserved_data'};
    }
    try { result.fourGateAudit = radarFourGateAudit_(register,radar,config,Date.now()); }
    catch (verificationError) {
      console.warn('Four-gate audit unavailable; verification policy stays fail-closed: ' +
        String(verificationError && verificationError.message || verificationError).slice(0,120));
      result.fourGateAudit = {status:'error_preserved_data',approved:0};
    }
    try { result.fastlaneAudit = radarFastlaneAudit_(radar,sourceSpecs,props,Date.now()); }
    catch (auditError) {
      console.warn('Fastlane audit unavailable; feed history preserved: ' +
        String(auditError && auditError.message || auditError).slice(0,120));
      result.fastlaneAudit = {status:'error_preserved_data'};
    }
    try { result.fourGateAudit = radarFourGateAudit_(register,radar,Date.now()); }
    catch (gateError) {
      console.warn('Four-gate evidence audit unavailable; candidates unchanged: ' +
        String(gateError && gateError.message || gateError).slice(0,120));
      result.fourGateAudit = {status:'error_preserved_data'};
    }
    props.setProperty('VACATURE_RADAR_LAST_RUN', JSON.stringify(result));
    radarUpdateDashboard_(radar, true, result, radarApplicationMetrics_(register, config));
    return result;
  } finally {
    lock.releaseLock();
  }
}

/**
 * Explicit owner-requested verification of existing Radar candidates.
 * Run manually from the EXISTING bound Apps Script project (no new trigger).
 * One bounded batch per call, preserving all user assessments and application data.
 * A result is provisional evidence only, never a verified application-ready role.
 */
function verifyVacatureRadarOnDemand() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(2000)) return {status:'busy',updated:0,requests:0};
  try {
    var started = Date.now();
    var register = SpreadsheetApp.openById(VACATURE_RADAR.registerId);
    var radar = SpreadsheetApp.openById(VACATURE_RADAR.radarId);
    var config = radarConfig_(register).config;
    if (String(config.allowed_work_locations || '').trim().toUpperCase() !== 'NL' ||
        String(config.remote_scope || '').trim().toLowerCase() !== 'worldwide' ||
        String(config.allowed_listing_languages || '').replace(/\s/g,'').toLowerCase() !== 'nl,en') {
      throw new Error('Remote Netherlands or language policy changed; verification disabled');
    }
    if ([VACATURE_RADAR.allowedSchedule,VACATURE_RADAR.legacySchedule,
         'on_demand_chatgpt_only'].indexOf(config.ingestion_schedule) === -1) {
      return {status:'disabled_by_live_config',updated:0,requests:0};
    }
    var result = radarVerifyExistingCandidates_(register,radar,config,started,
      PropertiesService.getScriptProperties());
    var dashboard = radar.getSheetByName('Dashboard');
    if (dashboard) radarUpdateVerificationDashboard_(dashboard,result,'op aanvraag');
    SpreadsheetApp.flush();
    return result;
  } finally {
    lock.releaseLock();
  }
}

/**
 * Run ONCE MANUALLY from the bound Apps Script editor.
 * This intentionally changes the prior on-demand-only policy.
 */
function enableVacatureRadar() {
  var register = SpreadsheetApp.openById(VACATURE_RADAR.registerId);
  var radar = SpreadsheetApp.openById(VACATURE_RADAR.radarId);
  radarTab_(radar, 'Nieuwe vacatures');
  var live = radarConfig_(register);
  var current = live.config.ingestion_schedule;
  if (['on_demand_chatgpt_only',VACATURE_RADAR.allowedSchedule,
       VACATURE_RADAR.legacySchedule].indexOf(current) === -1) {
    throw new Error('Unexpected existing ingestion schedule; do not override another controller');
  }
  var tab = radar.getSheetByName('Bronvondsten');
  if (!tab) {
    tab = radar.insertSheet('Bronvondsten');
    tab.getRange(1, 1, 1, RADAR_LEAD_COLUMNS.length).setValues([RADAR_LEAD_COLUMNS]);
    tab.setFrozenRows(1);
  }
  if (RADAR_LEAD_COLUMNS.some(function (value, i) {
    return tab.getRange(1, i + 1).getValue() !== value;
  })) throw new Error('Bronvondsten header conflict');
  var existing = ScriptApp.getProjectTriggers().filter(function (trigger) {
    return trigger.getHandlerFunction() === 'runVacatureRadar';
  });
  if (existing.length > 1) throw new Error('Multiple radar triggers: inspect before proceeding');
  if (!existing.length) {
    ScriptApp.newTrigger('runVacatureRadar').timeBased().everyMinutes(30).create();
    PropertiesService.getScriptProperties().setProperty('VACATURE_RADAR_TRIGGER_30M_V1','done');
  } else {
    radarEnsure30MinuteTrigger_(PropertiesService.getScriptProperties());
  }
  radarTab_(register, 'Config').getRange(live.rows.ingestion_schedule, 2)
    .setValue(VACATURE_RADAR.allowedSchedule);
  radarUpdateDashboard_(radar, true, null);
  SpreadsheetApp.flush();
  return {status: 'installed', intervalMinutes: 30, usesCloudflare: false};
}

function disableVacatureRadar() {
  ScriptApp.getProjectTriggers().forEach(function (trigger) {
    if (trigger.getHandlerFunction() === 'runVacatureRadar') ScriptApp.deleteTrigger(trigger);
  });
  var register = SpreadsheetApp.openById(VACATURE_RADAR.registerId);
  var live = radarConfig_(register);
  if ([VACATURE_RADAR.allowedSchedule,VACATURE_RADAR.legacySchedule]
      .indexOf(live.config.ingestion_schedule) !== -1) {
    radarTab_(register, 'Config').getRange(live.rows.ingestion_schedule, 2)
      .setValue('on_demand_chatgpt_only');
  }
  radarUpdateDashboard_(SpreadsheetApp.openById(VACATURE_RADAR.radarId), false, null);
  return {status: 'paused', dataPreserved: true};
}
