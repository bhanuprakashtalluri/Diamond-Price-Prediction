import math

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from wtforms import FloatField, PasswordField, RadioField, SelectField, StringField
from wtforms.validators import DataRequired, Email, EqualTo, InputRequired, Length, Optional, Regexp, ValidationError

from ml import CATEGORIES, NUMERIC_LIMITS


class FiniteRange:
    def __init__(self, name):
        self.minimum, self.maximum = NUMERIC_LIMITS[name]

    def __call__(self, form, field):
        if field.data is None or not math.isfinite(field.data):
            raise ValidationError("Enter a finite number.")
        if not self.minimum <= field.data <= self.maximum:
            raise ValidationError(f"Enter a value between {self.minimum} and {self.maximum}.")


class UsernameOrEmail:
    def __call__(self, form, field):
        if "@" in field.data:
            Email(message="Enter a valid email address.")(form, field)
        else:
            Regexp(
                r"^[A-Za-z0-9_-]+$",
                message="Enter an email address or a username using letters, numbers, underscores or hyphens.",
            )(form, field)


class LoginForm(FlaskForm):
    username = StringField(
        "Username or email",
        filters=[lambda value: value.strip() if value else value],
        validators=[DataRequired(), Length(max=254)],
    )
    password = PasswordField("Password", validators=[DataRequired(), Length(max=128)])


class RegisterForm(LoginForm):
    username = StringField(
        "Username or email",
        filters=[lambda value: value.strip() if value else value],
        validators=[
            DataRequired(),
            Length(min=3, max=254),
            UsernameOrEmail(),
        ],
    )
    email = StringField(
        "Email address",
        filters=[lambda value: value.strip() if value else value],
        validators=[Optional(), Email(), Length(max=254)],
    )
    password = PasswordField(
        "Password", validators=[DataRequired(), Length(min=12, max=128)]
    )
    confirm_password = PasswordField(
        "Confirm password", validators=[DataRequired(), EqualTo("password")]
    )


class UploadForm(FlaskForm):
    csv_file = FileField(
        "Diamond CSV",
        validators=[FileRequired(), FileAllowed(["csv"], "Choose a .csv file.")],
    )
    mode = RadioField(
        "Dataset action",
        choices=[
            ("append", "Add these rows to the current dataset"),
            ("replace", "Replace the current dataset"),
        ],
        default="append",
        validators=[InputRequired()],
    )


class PredictionForm(FlaskForm):
    carat = FloatField("Carat (ct)", validators=[InputRequired(), FiniteRange("carat")])
    cut = SelectField("Cut", choices=CATEGORIES["cut"], default="Ideal")
    color = SelectField("Color", choices=CATEGORIES["color"], default="G")
    clarity = SelectField("Clarity", choices=CATEGORIES["clarity"], default="VS2")
    depth = FloatField("Depth (%)", validators=[InputRequired(), FiniteRange("depth")])
    table = FloatField("Table (%)", validators=[InputRequired(), FiniteRange("table")])
    x = FloatField("Length x (mm)", validators=[InputRequired(), FiniteRange("x")])
    y = FloatField("Width y (mm)", validators=[InputRequired(), FiniteRange("y")])
    z = FloatField("Height z (mm)", validators=[InputRequired(), FiniteRange("z")])
