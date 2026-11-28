import { DiscoveryProfiles } from './discovery-profiles';
import { vi } from 'vitest';
const key = 'recomendai.discovery-profiles.v1';
describe('Perfis locais', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
  });
  it('ignora JSON corrompido ou configurações inválidas', () => {
    const store = new DiscoveryProfiles();
    localStorage.setItem(key, 'invalid');
    expect(store.read()).toEqual([]);
    localStorage.setItem(
      key,
      JSON.stringify([{ name: 'Teste', settings: { profile: 'unknown' } }]),
    );
    expect(store.read()).toEqual([]);
  });
  it('permite usar a aplicação quando o armazenamento está bloqueado', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    expect(new DiscoveryProfiles().read()).toEqual([]);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    expect(() => new DiscoveryProfiles().write([])).toThrow();
  });
});
