// Native cleanup's metadata input type; metadata collection belongs to the adapter.
export interface PackageDefinition {
  name: string;
  version: string;
  path: string;
  targets: Array<string>;
}
export type Packages = Array<PackageDefinition>;

