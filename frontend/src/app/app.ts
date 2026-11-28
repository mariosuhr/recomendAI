import {
  Component,
  ElementRef,
  ViewChild,
  inject,
  signal,
  computed,
  OnDestroy,
} from '@angular/core';
import { environment } from '../environments/environment';
import { DecimalPipe } from '@angular/common';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { HttpErrorResponse } from '@angular/common/http';
import { Subscription, catchError, from, map, mergeMap, of } from 'rxjs';
import { Api, Details, LETTERBOXD, Movie, Result } from './api';
import { DiscoveryProfiles, DiscoveryProfile, DiscoverySettings } from './discovery-profiles';

type UploadField = 'letterboxd_zip' | 'ratings_file' | 'watched_file';

@Component({
  selector: 'app-root',
  imports: [ReactiveFormsModule, DecimalPipe],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App implements OnDestroy {
  private api = inject(Api);
  private fb = inject(FormBuilder);
  private profileStore = inject(DiscoveryProfiles);
  savedProfiles = signal<DiscoveryProfile[]>(this.profileStore.read());
  selectedProfile = signal('');
  creatingProfile = signal(false);
  profileName = this.fb.nonNullable.control('');
  profileMessage = signal('');
  availableGenres = signal<string[]>([]);
  genreError = signal('');
  private genreRequest?: Subscription;
  private formChanges?: Subscription;
  @ViewChild('dialog') dialog!: ElementRef<HTMLDialogElement>;
  readonly source = LETTERBOXD;
  readonly zipLimitLabel = environment.maxUploadBytes ? '4 MB' : '50 MiB';
  readonly csvLimitLabel = environment.maxUploadBytes ? '4 MB' : '10 MiB';
  mode = signal<'zip' | 'csv'>('zip');
  files = signal<Partial<Record<UploadField, File>>>({});
  busy = signal(false);
  error = signal('');
  result = signal<Result | null>(null);
  metadata = signal<Record<string, Details>>({});
  selected = signal<Movie | null>(null);
  failedImages = signal<Record<string, boolean>>({});
  currentPage = signal(1);
  pageSize = signal(10);
  visibleMovies = computed(() => {
    const start = (this.currentPage() - 1) * this.pageSize();
    return this.result()?.recommendations.slice(start, start + this.pageSize()) || [];
  });
  pageNumbers = computed(() =>
    Array.from(
      {
        length: Math.min(
          5,
          Math.ceil((this.result()?.recommendations.length || 0) / this.pageSize()),
        ),
      },
      (_, index) => index + 1,
    ),
  );
  private detailRequest?: Subscription;
  private requests = new Subscription();
  form = this.fb.nonNullable.group({
    limit: [10, [Validators.required, Validators.min(1), Validators.max(50)]],
    profile: this.fb.nonNullable.control<'mainstream' | 'unrestricted'>('mainstream'),
    min_runtime_minutes: [60, [Validators.required, Validators.min(0), Validators.max(600)]],
    min_letterboxd_ratings: [
      10000,
      [Validators.required, Validators.min(0), Validators.max(1000000000)],
    ],
    max_letterboxd_ratings: this.fb.control<number | null>(null, [
      Validators.min(0),
      Validators.max(1_000_000_000),
    ]),
    genres: this.fb.nonNullable.control<string[]>([]),
    exclude_concerts: [true],
    exclude_extras: [true],
  });
  constructor() {
    this.formChanges = this.form.valueChanges.subscribe(() => this.selectedProfile.set(''));
  }
  loadGenres(event?: Event) {
    if (event && !(event.target as HTMLDetailsElement).open) return;
    if (this.availableGenres().length || (this.genreRequest && !this.genreRequest.closed)) return;
    this.genreError.set('');
    this.genreRequest = this.api.genres().subscribe({
      next: (genres) => this.availableGenres.set(genres),
      error: () => this.genreError.set('Não foi possível carregar os gêneros. Tente novamente.'),
    });
  }
  toggleGenre(genre: string) {
    const control = this.form.controls.genres;
    control.setValue(
      control.value.includes(genre)
        ? control.value.filter((g) => g !== genre)
        : [...control.value, genre],
    );
  }
  genreLabel(genre: string) {
    const labels: Record<string, string> = {
      Action: 'Ação',
      Adventure: 'Aventura',
      Animation: 'Animação',
      Comedy: 'Comédia',
      Crime: 'Crime',
      Documentary: 'Documentário',
      Drama: 'Drama',
      Family: 'Família',
      Fantasy: 'Fantasia',
      History: 'História',
      Horror: 'Terror',
      Music: 'Música',
      Mystery: 'Mistério',
      Romance: 'Romance',
      'Science Fiction': 'Ficção científica',
      'TV Movie': 'Filme para TV',
      Thriller: 'Suspense',
      War: 'Guerra',
      Western: 'Faroeste',
    };
    return labels[genre] || genre;
  }
  private validFilters(): boolean {
    const { min_letterboxd_ratings: minimum, max_letterboxd_ratings: maximum } =
      this.form.getRawValue();
    if (
      this.form.invalid ||
      !Object.values(this.form.getRawValue())
        .filter((v) => typeof v === 'number')
        .every(Number.isInteger)
    ) {
      this.form.markAllAsTouched();
      this.error.set(
        'Confira os filtros: quantidade entre 1 e 50, duração entre 0 e 600 e avaliações entre 0 e 1 bilhão, em números inteiros.',
      );
      return false;
    }
    if (maximum !== null && maximum < minimum) {
      this.error.set('O máximo de avaliações deve ser maior ou igual ao mínimo.');
      return false;
    }
    return true;
  }
  saveProfile() {
    this.profileMessage.set('');
    if (!this.validFilters()) return;
    const name = this.profileName.value.trim();
    if (!name || name.length > 40) {
      this.profileMessage.set('Informe um nome de até 40 caracteres.');
      return;
    }
    if (this.savedProfiles().some((p) => p.name.toLocaleLowerCase() === name.toLocaleLowerCase())) {
      this.profileMessage.set('Já existe um perfil com esse nome. Escolha outro nome.');
      return;
    }
    if (this.savedProfiles().length >= 20) {
      this.profileMessage.set('Você pode salvar até 20 perfis. Exclua um para criar outro.');
      return;
    }
    const profiles = [
      ...this.savedProfiles(),
      { name, settings: this.form.getRawValue() satisfies DiscoverySettings },
    ];
    try {
      this.profileStore.write(profiles);
      this.savedProfiles.set(profiles);
      this.selectedProfile.set(name);
      this.creatingProfile.set(false);
      this.profileName.setValue('');
      this.error.set('');
      this.profileMessage.set('Perfil salvo neste navegador.');
    } catch {
      this.profileMessage.set(
        'Não foi possível salvar. O armazenamento do navegador está indisponível.',
      );
    }
  }
  applyProfile(event: Event) {
    const name = (event.target as HTMLSelectElement).value;
    const profile = this.savedProfiles().find((p) => p.name === name);
    if (profile)
      this.form.patchValue({ ...profile.settings, genres: [...profile.settings.genres] });
    this.selectedProfile.set(name);
    this.profileMessage.set('');
    this.error.set('');
  }
  deleteProfile() {
    const profiles = this.savedProfiles().filter((p) => p.name !== this.selectedProfile());
    try {
      this.profileStore.write(profiles);
      this.savedProfiles.set(profiles);
      this.selectedProfile.set('');
      this.profileMessage.set('Perfil excluído. Os filtros atuais foram mantidos.');
    } catch {
      this.profileMessage.set('Não foi possível excluir o perfil do navegador.');
    }
  }
  switchMode(mode: 'zip' | 'csv') {
    this.mode.set(mode);
    this.files.set({});
    this.error.set('');
  }
  profileChanged() {
    const unrestricted = this.form.controls.profile.value === 'unrestricted';
    this.form.patchValue({
      min_runtime_minutes: unrestricted ? 0 : 60,
      min_letterboxd_ratings: unrestricted ? 0 : 10000,
      max_letterboxd_ratings: null,
      genres: [],
      exclude_concerts: !unrestricted,
      exclude_extras: !unrestricted,
    });
  }
  pick(event: Event, key: UploadField) {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (file) this.accept(file, key);
    input.value = '';
  }
  drop(event: DragEvent, key: UploadField) {
    event.preventDefault();
    if (event.dataTransfer?.files.length !== 1) {
      this.error.set('Selecione um arquivo por área de upload.');
      return;
    }
    this.accept(event.dataTransfer.files[0], key);
  }
  accept(file: File, key: UploadField) {
    if (this.busy()) return;
    const zip = key === 'letterboxd_zip';
    if (
      !file.name.toLowerCase().endsWith(zip ? '.zip' : '.csv') ||
      file.size > Math.min((zip ? 50 : 10) * 1024 * 1024, environment.maxUploadBytes ?? Infinity)
    ) {
      this.error.set(
        `Selecione um ${zip ? 'ZIP' : 'CSV'} de até ${zip ? this.zipLimitLabel : this.csvLimitLabel}.`,
      );
      return;
    }
    this.files.update((files) => ({ ...files, [key]: file }));
    this.error.set('');
  }
  remove(key: UploadField) {
    this.files.update((files) => {
      const next = { ...files };
      delete next[key];
      return next;
    });
  }
  submit() {
    if (this.busy()) return;
    const required = this.mode() === 'zip' ? 'letterboxd_zip' : 'ratings_file';
    if (!this.files()[required]) {
      this.error.set('Selecione o ZIP ou o arquivo de avaliações para continuar.');
      return;
    }
    if (!this.validFilters()) return;
    const uploadBytes = Object.values(this.files()).reduce(
      (total, file) => total + (file?.size || 0),
      0,
    );
    if (environment.maxUploadBytes && uploadBytes > environment.maxUploadBytes) {
      this.error.set(
        'Nesta versão online, os arquivos juntos podem ter até 4 MB. Envie apenas os CSVs necessários ou use a versão local para arquivos maiores.',
      );
      return;
    }
    this.requests.unsubscribe();
    this.requests = new Subscription();
    this.busy.set(true);
    this.error.set('');
    this.result.set(null);
    this.currentPage.set(1);
    this.pageSize.set(this.form.controls.limit.value);
    this.metadata.set({});
    this.failedImages.set({});
    const body = new FormData();
    body.append('pages', '5');
    Object.entries(this.files()).forEach(([key, file]) => {
      if (file) body.append(key, file);
    });
    Object.entries(this.form.getRawValue()).forEach(([key, value]) => {
      if (Array.isArray(value)) value.forEach((genre) => body.append(key, genre));
      else if (value !== null) body.append(key, String(value));
    });
    this.requests.add(
      this.api.recommend(body).subscribe({
        next: (result) => {
          this.result.set(result);
          this.busy.set(false);
          this.loadDetails(this.visibleMovies());
        },
        error: (error: HttpErrorResponse) => {
          this.busy.set(false);
          const message = error.error?.message;
          if (typeof message === 'string') {
            this.error.set(message);
          } else if (Array.isArray(error.error?.detail)) {
            this.error.set('Confira os arquivos e os valores dos filtros.');
          } else {
            this.error.set(
              error.status === 413
                ? 'O upload excede o limite desta hospedagem. Tente enviar apenas ratings.csv e watched.csv.'
                : error.status === 0
                  ? 'Não foi possível conectar ao backend. Verifique se ele está em execução.'
                  : 'Não foi possível gerar as recomendações. Tente novamente.',
            );
          }
        },
      }),
    );
  }
  goToPage(page: number) {
    if (
      !Number.isInteger(page) ||
      page < 1 ||
      page > this.pageNumbers().length ||
      page === this.currentPage()
    )
      return;
    this.currentPage.set(page);
    this.loadDetails(this.visibleMovies());
  }
  private loadDetails(movies: Movie[]) {
    this.detailRequest?.unsubscribe();
    const missing = movies.filter((movie) => !this.metadata()[movie.id]);
    this.detailRequest = from(missing)
      .pipe(
        mergeMap(
          (movie) =>
            this.api.details(movie.id).pipe(
              map((data) => ({ id: movie.id, data })),
              catchError(() => of({ id: movie.id, data: null })),
            ),
          4,
        ),
      )
      .subscribe(({ id, data }) => {
        if (data) this.metadata.update((values) => ({ ...values, [id]: data }));
      });
    this.requests.add(this.detailRequest);
  }
  open(movie: Movie) {
    this.selected.set(movie);
    this.dialog.nativeElement.showModal();
  }
  onDialogClick(event: MouseEvent): void {
    if (event.target === this.dialog.nativeElement) this.close();
  }
  close() {
    this.dialog.nativeElement.close();
    this.selected.set(null);
  }
  imageFailed(id: string) {
    this.failedImages.update((values) => ({ ...values, [id]: true }));
  }
  hideImage(event: Event): void {
    const image = event.target;
    if (image instanceof HTMLImageElement) image.hidden = true;
  }
  names(people: { name: string }[] = []) {
    return people.map((p) => p.name).join(', ');
  }
  ngOnDestroy() {
    this.requests.unsubscribe();
    this.genreRequest?.unsubscribe();
    this.formChanges?.unsubscribe();
  }
}
