import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';

interface Scenario { delayMs?: number; empty?: boolean; status?: number; prefix?: string; personIds?: number[]; results?: object[] }
interface MovieScenario { delayMs?: number; empty?: boolean; status?: number; prefix?: string; results?: object[] }
interface Filmography { body?: object; status?: number; delayMs?: number; retryAfter?: string }
interface MovieDetails { body?: object; status?: number; delayMs?: number }
interface LlmScenario { delayMs?: number; status?: number; titles?: string[] }
// Each input gets a one-hot vector: the axis of the first key it contains, else a fixed
// axis orthogonal to every scripted one. An input containing a failOn key fails the request.
interface EmbeddingScenario { axes?: Record<string, number>; failOn?: string[] }
interface Control {
  llm?: LlmScenario;
  embeddings?: EmbeddingScenario;
  scenarios?: Record<string, Scenario>;
  movieScenarios?: Record<string, MovieScenario>;
  filmographies?: Record<string, Filmography>;
  movieDetails?: Record<string, MovieDetails>;
}
const fixture = JSON.parse(await readFile(process.env.LUMIERE_TEST_FIXTURE_PATH ?? new URL('../../docs/samples/api/tmdb/v3/search/person.json', import.meta.url), 'utf8')) as { results: { name: string; [key: string]: unknown }[] };

const movieFixture = JSON.parse(await readFile(process.env.LUMIERE_TEST_MOVIE_FIXTURE_PATH ?? new URL('../../docs/samples/api/tmdb/v3/search/movie.json', import.meta.url), 'utf8')) as { results: { title: string; [key: string]: unknown }[] };

// Prompted-output reply for the sample note, shared with the eval dataset.
const noteTitles = JSON.parse(await readFile(process.env.LUMIERE_TEST_NOTE_OUTPUT_PATH ?? new URL('../../backend/evals/datasets/movie-title-text-extraction/search-note-1-output.json', import.meta.url), 'utf8')) as string[];

interface ChatRequest { model?: string; messages?: { role: string; content: unknown }[] }
function lastUserContent(body: ChatRequest): string | null {
  const content = body.messages?.filter(message => message.role === 'user').at(-1)?.content;
  if (typeof content === 'string') return content;
  if (Array.isArray(content)) return content.map(part => (part as { text?: string }).text ?? '').join('');
  return null;
}
// Photo requests carry the image as a data URL; only its media type is recorded, never the bytes.
function lastUserImageMediaTypes(body: ChatRequest): string[] {
  const content = body.messages?.filter(message => message.role === 'user').at(-1)?.content;
  if (!Array.isArray(content)) return [];
  return content.flatMap(part => {
    const url = (part as { type?: string; image_url?: { url?: string } }).type === 'image_url' ? (part as { image_url?: { url?: string } }).image_url?.url : undefined;
    const mediaType = url ? /^data:([^;,]+)[;,]/.exec(url)?.[1] : undefined;
    return mediaType ? [mediaType] : [];
  });
}

function emptyCounts() {
  return {
    llmTotal: 0, llmLastUserContent: null as string | null, llmLastModel: null as string | null, llmLastImageMediaTypes: [] as string[],
    movieTotal: 0, movieCompleted: 0, moviesByQuery: {} as Record<string, number>,
    total: 0, completed: 0, byQuery: {} as Record<string, number>,
    filmographyTotal: 0, filmographyCompleted: 0, byPerson: {} as Record<string, number>,
    embeddingsTotal: 0, embeddingsLastInputCount: 0,
    movieDetailsTotal: 0, byMovie: {} as Record<string, number>,
  };
}
let control: Control = {};
let counts = emptyCounts();
createServer(async (request, response) => {
  const url = new URL(request.url ?? '/', 'http://fixture.test');
  response.setHeader('Content-Type', 'application/json');
  response.setHeader('Cache-Control', 'no-store');
  if (url.pathname === '/health') { response.end('{}'); return; }
  if (url.pathname === '/__counts') { response.end(JSON.stringify(counts)); return; }
  if (url.pathname === '/__control' && request.method === 'POST') {
    let body = '';
    for await (const chunk of request) body += String(chunk);
    control = JSON.parse(body || '{}') as Control;
    counts = emptyCounts();
    response.end('{}');
    return;
  }

  // A delayed response belongs to the test that started it, even after a fixture reset.
  const current = counts;
  const currentControl = control;
  if (request.method === 'POST' && url.pathname === '/v1/chat/completions') {
    let raw = '';
    for await (const chunk of request) raw += String(chunk);
    const body = JSON.parse(raw || '{}') as ChatRequest;
    const scenario = currentControl.llm ?? {};
    current.llmTotal++;
    current.llmLastUserContent = lastUserContent(body);
    current.llmLastModel = body.model ?? null;
    current.llmLastImageMediaTypes = lastUserImageMediaTypes(body);
    if (scenario.delayMs) await new Promise(resolve => setTimeout(resolve, scenario.delayMs));
    response.statusCode = scenario.status ?? 200;
    if (response.statusCode !== 200) { response.end(JSON.stringify({ error: { message: 'fixture failure', type: 'server_error' } })); return; }
    response.end(JSON.stringify({
      id: 'fixture', object: 'chat.completion', created: 0, model: body.model ?? 'fixture-model',
      choices: [{ index: 0, finish_reason: 'stop', message: { role: 'assistant', content: JSON.stringify({ response: scenario.titles ?? noteTitles }) } }],
      usage: { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 },
    }));
    return;
  }
  if (request.method === 'POST' && url.pathname === '/v1/embeddings') {
    let raw = '';
    for await (const chunk of request) raw += String(chunk);
    const body = JSON.parse(raw || '{}') as { model?: string; input?: string | string[]; dimensions?: number };
    const inputs = typeof body.input === 'string' ? [body.input] : body.input ?? [];
    const scenario = currentControl.embeddings ?? {};
    current.embeddingsTotal++;
    current.embeddingsLastInputCount = inputs.length;
    if (inputs.some(input => scenario.failOn?.some(key => input.includes(key)))) {
      response.statusCode = 500;
      response.end(JSON.stringify({ error: { message: 'fixture failure', type: 'server_error' } }));
      return;
    }
    const dimensions = body.dimensions ?? 1536;
    const axisFor = (input: string) => Object.entries(scenario.axes ?? {}).find(([key]) => input.includes(key))?.[1] ?? dimensions - 1;
    response.end(JSON.stringify({
      object: 'list', model: body.model ?? 'fixture-embedding-model', usage: { prompt_tokens: 0, total_tokens: 0 },
      data: inputs.map((input, index) => {
        const embedding = new Array<number>(dimensions).fill(0);
        embedding[axisFor(input)] = 1;
        return { object: 'embedding', index, embedding };
      }),
    }));
    return;
  }
  const person = /^\/3\/person\/(\d+)$/.exec(url.pathname)?.[1];
  if (request.method === 'GET' && person && url.searchParams.get('append_to_response') === 'movie_credits') {
    const film = currentControl.filmographies?.[person] ?? { status: 404 };
    current.filmographyTotal++;
    current.byPerson[person] = (current.byPerson[person] ?? 0) + 1;
    if (film.delayMs) await new Promise(resolve => setTimeout(resolve, film.delayMs));
    current.filmographyCompleted++;
    response.statusCode = film.status ?? 200;
    if (film.retryAfter !== undefined) response.setHeader('Retry-After', film.retryAfter);
    response.end(JSON.stringify(film.body ?? {}));
    return;
  }
  const movie = /^\/3\/movie\/(\d+)$/.exec(url.pathname)?.[1];
  if (request.method === 'GET' && movie && url.searchParams.get('append_to_response') === 'credits') {
    // Unscripted movies answer 404, so the stored credits are served.
    const scripted = currentControl.movieDetails?.[movie] ?? { status: 404 };
    current.movieDetailsTotal++;
    current.byMovie[movie] = (current.byMovie[movie] ?? 0) + 1;
    if (scripted.delayMs) await new Promise(resolve => setTimeout(resolve, scripted.delayMs));
    response.statusCode = scripted.status ?? 200;
    response.end(JSON.stringify(scripted.body ?? {}));
    return;
  }
  if (request.method === 'GET' && url.pathname === '/3/search/movie') {
    const query = url.searchParams.get('query') ?? '';
    const scenario = currentControl.movieScenarios?.[query] ?? {};
    current.movieTotal++;
    current.moviesByQuery[query] = (current.moviesByQuery[query] ?? 0) + 1;
    if (scenario.delayMs) await new Promise(resolve => setTimeout(resolve, scenario.delayMs));
    current.movieCompleted++;
    response.statusCode = scenario.status ?? 200;
    const selected = scenario.results ?? movieFixture.results;
    const results = scenario.empty ? [] : selected.map(movie => ({ ...movie, ...('title' in movie && typeof movie.title === 'string' ? { title: (scenario.prefix ?? '') + movie.title } : {}) }));
    response.end(JSON.stringify({ ...movieFixture, results }));
    return;
  }
  if (url.pathname !== '/3/search/person') { response.statusCode = 404; response.end('{}'); return; }
  const query = url.searchParams.get('query') ?? '';
  current.total++;
  current.byQuery[query] = (current.byQuery[query] ?? 0) + 1;
  const scenario = currentControl.scenarios?.[query] ?? {};
  if (scenario.delayMs) await new Promise(resolve => setTimeout(resolve, scenario.delayMs));
  current.completed++;
  response.statusCode = scenario.status ?? 200;
  const selected = scenario.results ?? (scenario.personIds ? fixture.results.filter(person => scenario.personIds!.includes(Number(person.id))) : fixture.results);
  const results = scenario.empty ? [] : selected.map(person => ({ ...person, ...('name' in person && typeof person.name === 'string' ? { name: (scenario.prefix ?? '') + person.name } : {}) }));
  response.end(JSON.stringify({ ...fixture, results }));
}).listen(9000, '0.0.0.0');
