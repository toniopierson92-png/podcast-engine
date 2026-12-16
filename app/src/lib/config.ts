// Adresse du serveur et jeton d'accès de la bêta, gardés dans le coffre sécurisé du téléphone.
import * as SecureStoreNative from 'expo-secure-store';
import { Platform } from 'react-native';

// Sur le web (aperçu dans un navigateur), le coffre sécurisé n'existe pas : localStorage le remplace.
const SecureStore =
  Platform.OS === 'web'
    ? {
        getItemAsync: async (k: string) => globalThis.localStorage?.getItem(k) ?? null,
        setItemAsync: async (k: string, v: string) => globalThis.localStorage?.setItem(k, v),
        deleteItemAsync: async (k: string) => globalThis.localStorage?.removeItem(k),
      }
    : SecureStoreNative;

const URL_KEY = 'podfria.server';
const TOKEN_KEY = 'podfria.token';

export type Connection = { server: string; token: string };

export async function loadConnection(): Promise<Connection | null> {
  const [server, token] = await Promise.all([
    SecureStore.getItemAsync(URL_KEY),
    SecureStore.getItemAsync(TOKEN_KEY),
  ]);
  return server && token ? { server, token } : null;
}

export async function saveConnection(c: Connection): Promise<void> {
  await SecureStore.setItemAsync(URL_KEY, c.server.replace(/\/+$/, ''));
  await SecureStore.setItemAsync(TOKEN_KEY, c.token.trim());
}

export async function clearConnection(): Promise<void> {
  await SecureStore.deleteItemAsync(URL_KEY);
  await SecureStore.deleteItemAsync(TOKEN_KEY);
}

// Préférences simples de l'appli (pas secrètes, mais rangées au même endroit pour rester sur le téléphone).
export async function loadPref(key: string): Promise<string | null> {
  return SecureStore.getItemAsync(`podfria.pref.${key}`);
}

export async function savePref(key: string, value: string): Promise<void> {
  await SecureStore.setItemAsync(`podfria.pref.${key}`, value);
}
