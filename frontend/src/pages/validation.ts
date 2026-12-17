const emailPattern = /^\S+@\S+\.\S+$/;

export type LoginFieldErrors = {
  email?: string;
  password?: string;
};

export type RegisterFieldErrors = LoginFieldErrors & {
  name?: string;
};

function passwordError(password: string): string | undefined {
  if (!password) return "Введите пароль";
  if (password.length < 8 || password.length > 128) {
    return "Пароль должен быть от 8 до 128 символов";
  }
  return undefined;
}

export function validateLogin(email: string, password: string): LoginFieldErrors {
  const errors: LoginFieldErrors = {};
  if (!email.trim()) errors.email = "Введите электронную почту";
  else if (!emailPattern.test(email.trim())) errors.email = "Похоже, в почте опечатка";
  const passwordMessage = passwordError(password);
  if (passwordMessage) errors.password = passwordMessage;
  return errors;
}

export function validateRegister(name: string, email: string, password: string): RegisterFieldErrors {
  const errors: RegisterFieldErrors = validateLogin(email, password);
  if (!name.trim()) errors.name = "Введите имя";
  return errors;
}

export function hasErrors(errors: object): boolean {
  return Object.keys(errors).length > 0;
}
