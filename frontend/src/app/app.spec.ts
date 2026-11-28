import { environment } from '../environments/environment';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { App } from './app';
const response = {
  model_version: 'test',
  recommendations: [
    { id: 'film', title: 'A Film', year: 2000, score: 6, estimated_rating: 5, fallback: false },
  ],
  diagnostics: {
    watched_collected: 2,
    ratings_found: 1,
    movies_matched: 1,
    ratings_used: 1,
    personalization_ratio: 1,
    unmatched: [],
  },
  warnings: ['Aviso de cobertura'],
};
describe('Importação e recomendações', () => {
  let http: HttpTestingController;
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      imports: [App],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });
  afterEach(() => http.verify());
  it('orienta o envio e não envia sem arquivo', () => {
    const f = TestBed.createComponent(App);
    f.detectChanges();
    f.componentInstance.submit();
    expect(f.componentInstance.error()).toContain('Selecione');
    expect(f.nativeElement.textContent).toContain('Exportação ZIP');
  });
  it('envia ZIP e mantém recomendações quando metadados falham', async () => {
    const f = TestBed.createComponent(App);
    const app = f.componentInstance;
    app.accept(new File(['zip'], 'export.zip'), 'letterboxd_zip');
    app.submit();
    const req = http.expectOne('/api/v1/recommendations');
    expect(req.request.body.get('letterboxd_zip').name).toBe('export.zip');
    expect(req.request.body.get('ratings_file')).toBeNull();
    expect(req.request.body.get('profile')).toBe('mainstream');
    req.flush(response);
    http
      .expectOne('/api/v1/movies/film')
      .flush('error', { status: 503, statusText: 'Unavailable' });
    f.detectChanges();
    await f.whenStable();
    expect(f.nativeElement.textContent).toContain('A Film');
    expect(f.nativeElement.textContent).toContain('Aviso de cobertura');
    expect(f.nativeElement.textContent).not.toContain('6.00');
    expect(app.busy()).toBe(false);
  });
  it('troca modalidade, envia dois CSVs e redefine filtros', () => {
    const f = TestBed.createComponent(App);
    const app = f.componentInstance;
    app.accept(new File(['zip'], 'export.zip'), 'letterboxd_zip');
    app.switchMode('csv');
    expect(app.files()['letterboxd_zip']).toBeUndefined();
    app.accept(new File(['csv'], 'ratings.csv'), 'ratings_file');
    app.accept(new File(['csv'], 'watched.csv'), 'watched_file');
    app.form.patchValue({ profile: 'unrestricted' });
    app.profileChanged();
    app.submit();
    const req = http.expectOne('/api/v1/recommendations');
    expect(req.request.body.get('exclude_concerts')).toBe('false');
    expect(req.request.body.get('watched_file').name).toBe('watched.csv');
    req.flush({ ...response, recommendations: [] });
  });
  it('mostra mensagem do backend e rejeita formato inválido', () => {
    const app = TestBed.createComponent(App).componentInstance;
    app.accept(new File(['x'], 'not.csv'), 'letterboxd_zip');
    expect(app.files()['letterboxd_zip']).toBeUndefined();
    app.accept(new File(['x'], 'export.zip'), 'letterboxd_zip');
    app.submit();
    http
      .expectOne('/api/v1/recommendations')
      .flush(
        { code: 'INVALID_ZIP', message: 'ZIP corrompido' },
        { status: 422, statusText: 'Invalid' },
      );
    expect(app.error()).toBe('ZIP corrompido');
  });

  it('preserva a ação padrão dos links dentro do diálogo', () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentInstance.selected.set({
      ...response.recommendations[0],
      letterboxd_url: 'https://letterboxd.com/film/film/',
    });
    fixture.detectChanges();
    const dialog = fixture.nativeElement.querySelector('dialog') as HTMLDialogElement;
    const link = dialog.querySelector('.links a') as HTMLAnchorElement;
    let preventedByComponent = true;
    dialog.addEventListener(
      'click',
      (event) => {
        preventedByComponent = event.defaultPrevented;
        event.preventDefault(); // Avoid actual external navigation in the unit test.
      },
      { once: true },
    );
    link.click();
    expect(preventedByComponent).toBe(false);
    expect(link.href).toBe('https://letterboxd.com/film/film/');
    expect(link.target).toBe('_blank');
  });
  it('permite expandir as informações do modelo e fecha somente ao clicar no fundo', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    app.selected.set(response.recommendations[0]);
    fixture.detectChanges();
    const dialog = fixture.nativeElement.querySelector('dialog') as HTMLDialogElement;
    const details = dialog.querySelector('.dialog-body details') as HTMLDetailsElement;
    let closed = false;
    app.close = () => {
      closed = true;
    };
    (details.querySelector('summary') as HTMLElement).click();
    expect(details.open).toBe(true);
    expect(closed).toBe(false);
    (details.querySelector('summary') as HTMLElement).click();
    expect(details.open).toBe(false);
    dialog.click();
    expect(closed).toBe(true);
  });

  it('distingue falha do servidor de falha de conexão', () => {
    const app = TestBed.createComponent(App).componentInstance;
    app.accept(new File(['zip'], 'export.zip'), 'letterboxd_zip');
    app.submit();
    http.expectOne('/api/v1/recommendations').flush('Internal error', {
      status: 500,
      statusText: 'Internal Server Error',
    });
    expect(app.error()).toBe('Não foi possível gerar as recomendações. Tente novamente.');
    expect(app.busy()).toBe(false);
  });

  it('salva, restaura e exclui perfis sem guardar os arquivos', () => {
    const app = TestBed.createComponent(App).componentInstance;
    app.accept(new File(['private history'], 'export.zip'), 'letterboxd_zip');
    app.form.patchValue({
      limit: 20,
      min_letterboxd_ratings: 0,
      max_letterboxd_ratings: 5000,
      genres: ['Drama'],
    });
    app.profileName.setValue('Descobertas');
    app.saveProfile();
    expect(app.savedProfiles().length).toBe(1);
    expect(localStorage.getItem('recomendai.discovery-profiles.v1')).not.toContain(
      'private history',
    );
    const restored = TestBed.createComponent(App).componentInstance;
    const select = document.createElement('select');
    select.add(new Option('Descobertas', 'Descobertas'));
    select.value = 'Descobertas';
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: select });
    restored.applyProfile(event);
    expect(restored.form.controls.max_letterboxd_ratings.value).toBe(5000);
    expect(restored.form.controls.genres.value).toEqual(['Drama']);
    restored.deleteProfile();
    expect(restored.savedProfiles()).toEqual([]);
    expect(restored.form.controls.limit.value).toBe(20);
  });
  it('envia gêneros repetidos e máximo opcional no multipart', () => {
    const app = TestBed.createComponent(App).componentInstance;
    app.accept(new File(['zip'], 'export.zip'), 'letterboxd_zip');
    app.form.patchValue({ max_letterboxd_ratings: 20000, genres: ['Drama', 'Comedy'] });
    app.submit();
    const request = http.expectOne('/api/v1/recommendations');
    expect(request.request.body.getAll('genres')).toEqual(['Drama', 'Comedy']);
    expect(request.request.body.get('max_letterboxd_ratings')).toBe('20000');
    request.flush({ ...response, recommendations: [] });
  });
  it('rejeita máximo menor que mínimo e perfis duplicados', () => {
    const app = TestBed.createComponent(App).componentInstance;
    app.form.patchValue({ max_letterboxd_ratings: 100 });
    app.profileName.setValue('Teste');
    app.saveProfile();
    expect(app.savedProfiles()).toEqual([]);
    expect(app.error()).toContain('maior ou igual');
    app.form.patchValue({ max_letterboxd_ratings: null });
    app.saveProfile();
    app.profileName.setValue('teste');
    app.saveProfile();
    expect(app.savedProfiles().length).toBe(1);
    expect(app.profileMessage()).toContain('Já existe');
  });

  it('pagina sem nova busca, preserva a ordem e só carrega detalhes visíveis', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    app.form.controls.limit.setValue(2);
    app.accept(new File(['zip'], 'export.zip'), 'letterboxd_zip');
    app.submit();
    const request = http.expectOne('/api/v1/recommendations');
    expect(request.request.body.get('limit')).toBe('2');
    expect(request.request.body.get('pages')).toBe('5');
    const movies = Array.from({ length: 5 }, (_, index) => ({
      ...response.recommendations[0],
      id: 'film-' + index,
      title: 'Movie ' + index,
    }));
    request.flush({ ...response, recommendations: movies });
    for (const index of [0, 1])
      http.expectOne('/api/v1/movies/film-' + index).flush({ id: 'film-' + index });
    expect(app.visibleMovies().map((m) => m.id)).toEqual(['film-0', 'film-1']);
    expect(app.pageNumbers()).toEqual([1, 2, 3]);
    fixture.detectChanges();
    (fixture.nativeElement.querySelector('[aria-label="Página 2"]') as HTMLButtonElement).click();
    for (const index of [2, 3])
      http.expectOne('/api/v1/movies/film-' + index).flush({ id: 'film-' + index });
    expect(app.visibleMovies().map((m) => m.id)).toEqual(['film-2', 'film-3']);
    app.form.controls.limit.setValue(10); // Editing filters does not change an existing result page.
    app.goToPage(3);
    http.expectOne('/api/v1/movies/film-4').flush({ id: 'film-4' });
    expect(app.visibleMovies().map((m) => m.id)).toEqual(['film-4']);
    app.goToPage(4);
    expect(app.currentPage()).toBe(3);
    app.goToPage(1);
    expect(app.visibleMovies().length).toBe(2);
    http.expectNone('/api/v1/recommendations');
    http.expectNone('/api/v1/movies/film-0');
    app.submit();
    http.expectOne('/api/v1/recommendations').flush({ ...response, recommendations: [] });
    expect(app.currentPage()).toBe(1);
    expect(app.pageNumbers()).toEqual([]);
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.pagination')).toBeNull();
  });

  it('limita o total enviado na versão hospedada sem alterar o limite local', () => {
    const original = environment.maxUploadBytes;
    environment.maxUploadBytes = 4_000_000;
    try {
      const app = TestBed.createComponent(App).componentInstance;
      app.switchMode('csv');
      app.accept(new File([new Uint8Array(2_100_000)], 'ratings.csv'), 'ratings_file');
      app.accept(new File([new Uint8Array(2_100_000)], 'watched.csv'), 'watched_file');
      app.submit();
      expect(app.error()).toContain('juntos podem ter até 4 MB');
      expect(app.busy()).toBe(false);
      http.expectNone('/api/v1/recommendations');
      expect(app.zipLimitLabel).toBe('4 MB');
    } finally {
      environment.maxUploadBytes = original;
    }
  });
});
