mock_provider "null" {}

run "fixture_plan" {
  command = plan

  assert {
    condition     = null_resource.fixture.triggers == null
    error_message = "The smoke fixture needs no infrastructure inputs."
  }
}
